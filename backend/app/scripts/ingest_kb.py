"""CLI to ingest the official Alumnx AI Labs Knowledge Base into the database.

Usage:
  python -m app.scripts.ingest_kb --file ../path/to/alumnx_kb.md
  python -m app.scripts.ingest_kb --doc-url "https://docs.google.com/document/d/.../edit"
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.db.database import get_session_factory, init_db
from app.services.kb_service import fetch_google_doc_text, ingest_text


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Alumnx Knowledge Base into kb_chunks")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", type=str, help="Path to local .md or .txt export of the KB")
    group.add_argument("--doc-url", type=str, help="Publicly shared Google Docs URL")
    parser.add_argument("--source", type=str, default="alumnx_kb", help="Document source identifier")
    args = parser.parse_args()

    init_db()
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    else:
        text = fetch_google_doc_text(args.doc_url)

    db = get_session_factory()()
    try:
        count = ingest_text(db, text=text, doc_source=args.source, replace_existing=True)
        print(f"Ingested {count} chunk(s) into kb_chunks (source={args.source}).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
