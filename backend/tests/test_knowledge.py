import asyncio
import io
import json
import os
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.knowledge import delete_document, extract_chunks, ingest_pdf
from app.knowledge_cli import parser
from app.models import KnowledgeChunk, KnowledgeCollection, KnowledgeDocument, KnowledgeEmbedding


def make_pdf(*pages: str) -> bytes:
    writer = PdfWriter()
    for content in pages:
        page = writer.add_blank_page(width=200, height=200)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 10 100 Td ({content}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_extract_chunks_keeps_page_boundaries_and_overlap():
    chunks = extract_chunks(make_pdf("abcdefghij", "", "xyz"), 6, 2)
    assert [(c.page_number, c.content) for c in chunks] == [
        (1, "abcdef"),
        (1, "efghij"),
        (3, "xyz"),
    ]


@pytest.mark.parametrize("size,overlap", [(0, 0), (3, -1), (3, 3), (3, 4)])
def test_invalid_chunk_configuration(size, overlap):
    with pytest.raises(ValueError, match="chunk size"):
        extract_chunks(make_pdf("text"), size, overlap)


def test_empty_pdf_fails():
    with pytest.raises(ValueError, match="no extractable text"):
        extract_chunks(make_pdf(""), 10, 0)


def test_encrypted_pdf_fails():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("password")
    output = io.BytesIO()
    writer.write(output)
    with pytest.raises(ValueError, match="Encrypted PDFs"):
        extract_chunks(output.getvalue(), 10, 0)


def test_cli_requires_explicit_admin_operation_and_collection():
    with pytest.raises(SystemExit):
        parser().parse_args(["ingest", "file.pdf"])
    args = parser().parse_args(["delete", "--collection", "docs", "--name", "a.pdf"])
    assert (args.command, args.collection, args.name) == ("delete", "docs", "a.pdf")


class FakeEmbeddings:
    dimensions = 768

    def __init__(self):
        self.calls = []
        self.fail = False
        self.fail_at = None

    async def aembed_documents(self, texts):
        self.calls.append(texts)
        if self.fail or len(self.calls) == self.fail_at:
            raise RuntimeError("embedding failed")
        return [[0.25] * self.dimensions for _ in texts]


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="requires disposable PostgreSQL"
)
def test_persistence_idempotency_models_replacement_and_deletion(monkeypatch):
    url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", url)
    subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"], cwd=Path(__file__).parents[1], check=True
    )
    collection = f"test-{uuid.uuid4()}"

    async def exercise():
        engine = create_async_engine(url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        service = FakeEmbeddings()
        original = make_pdf("abcdefghij", "more")
        replacement = make_pdf("replacement")

        async def ingest(pdf=original, model="embeddinggemma", **kwargs):
            async with factory() as session, session.begin():
                return await ingest_pdf(
                    session,
                    collection=collection,
                    name="example.pdf",
                    pdf=pdf,
                    model=model,
                    embeddings=service,
                    chunk_size=6,
                    overlap=2,
                    **kwargs,
                )

        async def counts():
            async with factory() as session:
                docs = await session.scalar(
                    select(func.count())
                    .select_from(KnowledgeDocument)
                    .join(KnowledgeCollection)
                    .where(KnowledgeCollection.name == collection)
                )
                chunks = await session.scalar(
                    select(func.count())
                    .select_from(KnowledgeChunk)
                    .join(KnowledgeDocument)
                    .join(KnowledgeCollection)
                    .where(KnowledgeCollection.name == collection)
                )
                vectors = await session.scalar(
                    select(func.count())
                    .select_from(KnowledgeEmbedding)
                    .join(KnowledgeChunk)
                    .join(KnowledgeDocument)
                    .join(KnowledgeCollection)
                    .where(KnowledgeCollection.name == collection)
                )
                return docs, chunks, vectors

        try:
            results = await asyncio.gather(ingest(), ingest())
            assert sorted(results) == ["ingested", "unchanged"]
            assert await counts() == (1, 3, 3)
            service.calls.clear()
            assert await ingest() == "unchanged"
            assert not service.calls
            assert await ingest(model="qwen3-embedding:0.6b") == "ingested"
            assert await counts() == (1, 3, 6)
            with pytest.raises(ValueError, match="--replace"):
                await ingest(pdf=replacement)
            assert await counts() == (1, 3, 6)
            service.fail = True
            with pytest.raises(RuntimeError, match="embedding failed"):
                await ingest(pdf=replacement, replace=True)
            assert await counts() == (1, 3, 6)
            service.fail = False
            service.calls.clear()
            service.fail_at = 2
            with pytest.raises(RuntimeError, match="embedding failed"):
                await ingest(pdf=make_pdf("x" * 140), replace=True)
            assert len(service.calls) == 2
            assert await counts() == (1, 3, 6)
            service.fail_at = None
            assert await ingest(pdf=replacement, replace=True) == "replaced"
            assert await counts() == (1, 3, 3)
            # A fresh pool must observe the committed data, independent of sessions.
            await engine.dispose()
            assert await counts() == (1, 3, 3)
            async with factory() as session, session.begin():
                assert await delete_document(session, collection=collection, name="example.pdf")
                assert not await delete_document(session, collection=collection, name="example.pdf")
            assert await counts() == (0, 0, 0)
        finally:
            async with factory() as session, session.begin():
                await session.execute(
                    delete(KnowledgeCollection).where(KnowledgeCollection.name == collection)
                )
            await engine.dispose()

    asyncio.run(exercise())


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="requires disposable PostgreSQL"
)
def test_cli_with_ollama_client(monkeypatch, tmp_path):
    collection = f"cli-test-{uuid.uuid4()}"
    requests = []

    class OllamaHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            payload = json.dumps(
                {"model": body["model"], "embeddings": [[0.25] * 768 for _ in body["input"]]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), OllamaHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("EMBEDDING_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("EMBEDDING_MODEL", "embeddinggemma")
    monkeypatch.setenv("EMBEDDING_MODELS", "embeddinggemma,qwen3-embedding:0.6b")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "768")
    monkeypatch.setenv("KNOWLEDGE_RETRIEVAL_ENABLED", "true")
    monkeypatch.setenv("KNOWLEDGE_COLLECTIONS", collection)
    pdf = tmp_path / "example.pdf"
    pdf.write_bytes(make_pdf("a short document"))
    cwd = Path(__file__).parents[1]

    def cli(*args):
        return subprocess.run(
            ["uv", "run", "python", "-m", "app.knowledge_cli", *args],
            cwd=cwd,
            text=True,
            capture_output=True,
            check=True,
        )

    async def cleanup():
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    delete(KnowledgeCollection).where(KnowledgeCollection.name == collection)
                )
        finally:
            await engine.dispose()

    try:
        subprocess.run(["uv", "run", "alembic", "upgrade", "head"], cwd=cwd, check=True)
        assert cli("ingest", str(pdf), "--collection", collection).stdout.strip() == "ingested"
        assert requests[0][0] == "/api/embed"
        assert requests[0][1]["model"] == "embeddinggemma"
        assert requests[0][1]["input"] == ["a short document"]
        assert cli("ingest", str(pdf), "--collection", collection).stdout.strip() == "unchanged"
        assert len(requests) == 1
        matches = json.loads(
            cli(
                "search",
                "what is this?",
                "--collection",
                collection,
                "--top-k",
                "2",
                "--min-similarity",
                "0.5",
                "--max-context-chars",
                "7",
            ).stdout
        )
        assert len(matches) == 1
        assert matches[0]["collection"] == collection
        assert matches[0]["document_name"] == pdf.name
        assert matches[0]["page_number"] == 1
        assert matches[0]["content"] == "a short"
        assert matches[0]["truncated"] is True
        assert matches[0]["similarity"] == pytest.approx(1.0)
        assert requests[1][1]["input"] == ["what is this?"]
        assert (
            cli("delete", "--collection", collection, "--name", pdf.name).stdout.strip()
            == "deleted"
        )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        asyncio.run(cleanup())
