"""PostgreSQL + pgvector adapter. Each RAG has its own database; chunks live in schema rag."""

import json

import psycopg

from app.application.conversations import ConversationTurn, SourceFragment
from app.application.ports import Chunk, Hit, SourceSummary, StoredVector

SCHEMA = "rag"


class PgVectorStore:
    def __init__(self, database_url: str):
        self._database_url = database_url

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._database_url)

    def ensure_schema(self, dimensions: int) -> None:
        with self._connect() as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
            conn.execute(
                f"""CREATE TABLE IF NOT EXISTS {SCHEMA}.chunks (
                        id bigserial PRIMARY KEY,
                        source_name text NOT NULL,
                        chunk_index integer NOT NULL,
                        content text NOT NULL,
                        embedding vector({int(dimensions)}) NOT NULL,
                        embedding_model text NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now(),
                        UNIQUE (source_name, chunk_index))"""
            )
            # Conversation turns are indexed in the same table so search can recall them.
            conn.execute(
                f"ALTER TABLE {SCHEMA}.chunks ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'document', "
                "ADD COLUMN IF NOT EXISTS author_id text, ADD COLUMN IF NOT EXISTS agent_name text"
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON {SCHEMA}.chunks "
                "USING hnsw (embedding vector_cosine_ops)"
            )

    def replace_source(self, source_name, chunks, vectors, model_name) -> None:
        rows = [
            (source_name, c.chunk_index, c.content, _literal(v), model_name, c.kind, c.author_id, c.agent_name)
            for c, v in zip(chunks, vectors, strict=True)
        ]
        with self._connect() as conn:
            conn.execute(f"DELETE FROM {SCHEMA}.chunks WHERE source_name = %s", (source_name,))
            with conn.cursor() as cur:
                cur.executemany(
                    f"INSERT INTO {SCHEMA}.chunks (source_name, chunk_index, content, embedding, embedding_model, "
                    "kind, author_id, agent_name) VALUES (%s, %s, %s, %s::vector, %s, %s, %s, %s)",
                    rows,
                )

    def sources(self) -> list[str]:
        with self._connect() as conn:
            return [r[0] for r in conn.execute(f"SELECT DISTINCT source_name FROM {SCHEMA}.chunks ORDER BY 1")]

    def summaries(self) -> list[SourceSummary]:
        # Conversation turns are searchable but are not listed as documents.
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT source_name, count(*) FROM {SCHEMA}.chunks WHERE kind = 'document' "
                "GROUP BY source_name ORDER BY source_name"
            ).fetchall()
        return [SourceSummary(r[0], int(r[1])) for r in rows]

    def load_source(self, source_name: str) -> list[Chunk]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT source_name, chunk_index, content, kind, author_id, agent_name FROM {SCHEMA}.chunks "
                "WHERE source_name = %s ORDER BY chunk_index",
                (source_name,),
            ).fetchall()
        return [Chunk(*row) for row in rows]

    def embedding_models(self) -> set[str]:
        with self._connect() as conn:
            return {r[0] for r in conn.execute(f"SELECT DISTINCT embedding_model FROM {SCHEMA}.chunks")}

    def search(self, vector, limit) -> list[Hit]:
        literal = _literal(vector)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT source_name, chunk_index, content, 1 - (embedding <=> %s::vector) AS score, "
                f"kind, author_id, agent_name FROM {SCHEMA}.chunks ORDER BY embedding <=> %s::vector LIMIT %s",
                (literal, literal, limit),
            ).fetchall()
        return [
            Hit(source_name=r[0], chunk_index=r[1], content=r[2], score=float(r[3]),
                kind=r[4], author_id=r[5], agent_name=r[6])
            for r in rows
        ]

    def stored_vectors(self, limit: int) -> list[StoredVector]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT source_name, chunk_index, embedding::text FROM {SCHEMA}.chunks "
                "ORDER BY source_name, chunk_index LIMIT %s",
                (limit,),
            ).fetchall()
        return [
            StoredVector(source_name=r[0], chunk_index=r[1], vector=[float(x) for x in r[2].strip("[]").split(",")])
            for r in rows
        ]


class PgConversationStore:
    """Conversation turns share the RAG database, schema rag."""

    def __init__(self, database_url: str):
        self._database_url = database_url

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._database_url)

    def ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
            conn.execute(
                f"""CREATE TABLE IF NOT EXISTS {SCHEMA}.conversation_turns (
                        id bigserial PRIMARY KEY,
                        conversation_id text NOT NULL,
                        agent_name text NOT NULL,
                        author_id text NOT NULL,
                        question text NOT NULL,
                        answer text NOT NULL,
                        sources jsonb NOT NULL DEFAULT '[]'::jsonb,
                        created_at timestamptz NOT NULL DEFAULT now())"""
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS conversation_turns_conversation_idx "
                f"ON {SCHEMA}.conversation_turns (conversation_id, created_at)"
            )

    def append_turn(self, turn: ConversationTurn) -> None:
        sources = [
            {"source_name": s.source_name, "chunk_index": s.chunk_index, "content": s.content, "score": s.score}
            for s in turn.sources
        ]
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO {SCHEMA}.conversation_turns "
                "(conversation_id, agent_name, author_id, question, answer, sources) "
                "VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
                (turn.conversation_id, turn.agent_name, turn.author_id, turn.question, turn.answer,
                 json.dumps(sources)),
            )

    def recent_turns(self, limit: int) -> list[ConversationTurn]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT conversation_id, agent_name, author_id, question, answer, sources, created_at "
                f"FROM {SCHEMA}.conversation_turns ORDER BY created_at DESC, id DESC LIMIT %s",
                (limit,),
            ).fetchall()
        return [
            ConversationTurn(
                conversation_id=r[0], agent_name=r[1], author_id=r[2], question=r[3], answer=r[4],
                sources=[SourceFragment(**s) for s in r[5]], occurred_at=r[6],
            )
            for r in rows
        ]


def _literal(vector: list[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"
