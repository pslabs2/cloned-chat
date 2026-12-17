"""Trusted administrator CLI; access is controlled by the host and database credentials."""

import argparse
import asyncio
from pathlib import Path

from .config import get_settings
from .database import get_session_factory
from .embeddings import get_embeddings, resolve_embedding_model
from .knowledge import delete_document, ingest_pdf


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
        else:
            if not await delete_document(session, collection=args.collection, name=args.name):
                raise ValueError("Document not found")
            result = "deleted"
    print(result)


def main() -> None:
    args = parser().parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
