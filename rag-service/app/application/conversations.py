"""Conversation turns: who asked what to which agent, and the fragments that were used."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import uuid4

from app.application.ports import CONVERSATION_KIND, Chunk, ChunkStore, Embedder
from app.domain.access import RagPrincipal
from app.domain.documents import chunk_text


@dataclass(frozen=True)
class SourceFragment:
    source_name: str
    chunk_index: int
    content: str
    score: float


@dataclass(frozen=True)
class ConversationTurn:
    conversation_id: str
    agent_name: str
    author_id: str
    question: str
    answer: str
    sources: list[SourceFragment] = field(default_factory=list)
    occurred_at: datetime | None = None


class ConversationStore(Protocol):
    def ensure_schema(self) -> None: ...

    def append_turn(self, turn: ConversationTurn) -> None: ...

    def recent_turns(self, limit: int) -> list[ConversationTurn]: ...


class RecordConversationTurn:
    """Stores the turn and indexes it, so later searches can recall it with its author."""

    def __init__(self, store: ConversationStore, chunks: ChunkStore, embedder: Embedder):
        self._store = store
        self._chunks = chunks
        self._embedder = embedder

    def __call__(self, principal: RagPrincipal, turn: ConversationTurn) -> None:
        # The author always comes from the verified token, never from the request body.
        recorded = ConversationTurn(
            conversation_id=turn.conversation_id,
            agent_name=turn.agent_name,
            author_id=principal.user_id,
            question=turn.question,
            answer=turn.answer,
            sources=turn.sources,
        )
        self._store.append_turn(recorded)
        self._index(recorded)

    def _index(self, turn: ConversationTurn) -> None:
        pieces = chunk_text(f"Pregunta: {turn.question}\nRespuesta: {turn.answer}")
        if not pieces:
            return
        source_name = f"conversacion/{turn.conversation_id}/{uuid4().hex}"
        chunks = [
            Chunk(source_name, index, piece, kind=CONVERSATION_KIND,
                  author_id=turn.author_id, agent_name=turn.agent_name)
            for index, piece in enumerate(pieces)
        ]
        vectors = self._embedder.embed_passages(pieces)
        self._chunks.replace_source(source_name, chunks, vectors, self._embedder.model_name)


class ListConversationTurns:
    def __init__(self, store: ConversationStore):
        self._store = store

    def __call__(self, limit: int) -> list[ConversationTurn]:
        return self._store.recent_turns(limit)
