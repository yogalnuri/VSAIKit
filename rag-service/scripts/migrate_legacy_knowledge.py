"""One-off migration: copies legacy knowledge_chunks of one project into its RAG.

Chunks are regrouped by source_name (ordered by id) and re-ingested through POST /v1/documents,
so the RAG re-chunks and re-embeds them. Agent-scoped chunks become project-level documents.

Usage (dry run first):
    python scripts/migrate_legacy_knowledge.py --legacy-db-url postgresql://... \
        --project-id <uuid> --rag-url http://localhost:8080/rag/<slug> --token <write-token> --dry-run
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import OrderedDict

import psycopg


def load_documents(legacy_db_url: str, project_id: str) -> "OrderedDict[str, str]":
    documents: "OrderedDict[str, list[str]]" = OrderedDict()
    with psycopg.connect(legacy_db_url) as conn:
        rows = conn.execute(
            "SELECT source_name, content FROM knowledge_chunks WHERE project_id = %s ORDER BY source_name, id",
            (project_id,),
        ).fetchall()
    for source_name, content in rows:
        documents.setdefault(source_name, []).append(content)
    return OrderedDict((name, "\n\n".join(parts)) for name, parts in documents.items())


def upload(rag_url: str, token: str, source_name: str, content: str) -> int:
    body = json.dumps({"source_name": source_name, "content": content}).encode("utf-8")
    request = urllib.request.Request(
        rag_url.rstrip("/") + "/v1/documents",
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--legacy-db-url", required=True)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--rag-url", required=True)
    parser.add_argument("--token", required=True, help="Write token issued for the project RAG")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    documents = load_documents(args.legacy_db_url, args.project_id)
    print(f"{len(documents)} documento(s) encontrados en la BBDD legacy.")
    for name, content in documents.items():
        if args.dry_run:
            print(f"  [dry-run] {name}: {len(content)} caracteres")
            continue
        status = upload(args.rag_url, args.token, name, content)
        print(f"  {name}: HTTP {status}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.HTTPError as exc:
        print(f"Error del RAG: HTTP {exc.code} {exc.read().decode('utf-8', 'replace')}", file=sys.stderr)
        sys.exit(1)
