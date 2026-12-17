"""Trusted administrator CLI; access is controlled by the host and database credentials."""

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from .config import get_settings
from .database import get_session_factory
from .embeddings import get_embeddings, resolve_embedding_model
from .knowledge import delete_document, ingest_pdf
from .knowledge_retrieval import retrieve_knowledge


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        description="Manage application-wide knowledge (administrators only)"
    )
    commands = root.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="Ingest a local PDF")
    ingest.add_argument("pdf", type=Path)
    ingest.add_argument("--collection", required=True)
    ingest.add_argument("--name", help="Stable document name (default: PDF filename)")
    ingest.add_argument("--model", help="Configured embedding model (default: EMBEDDING_MODEL)")
    ingest.add_argument("--chunk-size", type=int, default=1200, help="Characters per chunk")
    ingest.add_argument("--overlap", type=int, default=200, help="Overlapping characters per page")
    ingest.add_argument("--replace", action="store_true")
    remove = commands.add_parser("delete", help="Delete a document and all its embeddings")
    remove.add_argument("--collection", required=True)
    remove.add_argument("--name", required=True)
    search = commands.add_parser("search", help="Search knowledge using semantic similarity")
    search.add_argument("query")
    search.add_argument("--collection", action="append", dest="collections")
    search.add_argument("--model", help="Configured embedding model (default: EMBEDDING_MODEL)")
    search.add_argument("--top-k", type=int, default=5)
    search.add_argument("--min-similarity", type=float, default=0.0)
    search.add_argument("--max-context-chars", type=int, default=4000)
    return root


async def run(args: argparse.Namespace) -> None:
    if args.command == "ingest":
        model = resolve_embedding_model(args.model, get_settings())
        if model is None:
            raise ValueError("An embedding model is required")
        pdf = args.pdf.read_bytes()
        service = get_embeddings(model)
    async with get_session_factory()() as session, session.begin():
        if args.command == "ingest":
            result = await ingest_pdf(
                session,
                collection=args.collection,
                name=args.name if args.name is not None else args.pdf.name,
                pdf=pdf,
                model=model,
                embeddings=service,
                chunk_size=args.chunk_size,
                overlap=args.overlap,
                replace=args.replace,
            )
        elif args.command == "delete":
            if not await delete_document(session, collection=args.collection, name=args.name):
                raise ValueError("Document not found")
            result = "deleted"
        else:
            matches = await retrieve_knowledge(
                session,
                args.query,
                model=args.model,
                collections=args.collections,
                top_k=args.top_k,
                min_similarity=args.min_similarity,
                max_context_chars=args.max_context_chars,
            )
            result = json.dumps(
                [asdict(match) for match in matches], default=str, ensure_ascii=False
            )
    print(result)


def main() -> None:
    args = parser().parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
