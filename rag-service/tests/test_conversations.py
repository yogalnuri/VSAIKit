from app.application.conversations import ConversationTurn, RecordConversationTurn, SourceFragment
from app.application.ports import CONVERSATION_KIND, Chunk
from app.domain.access import RagPrincipal


class MemoryConversations:
    def __init__(self):
        self.turns: list[ConversationTurn] = []

    def ensure_schema(self) -> None:
        return None

    def append_turn(self, turn: ConversationTurn) -> None:
        self.turns.append(turn)

    def recent_turns(self, limit: int) -> list[ConversationTurn]:
        return self.turns[-limit:]


class MemoryChunks:
    def __init__(self):
        self.sources: dict[str, list[Chunk]] = {}

    def replace_source(self, source_name, chunks, vectors, model_name):
        self.sources[source_name] = chunks


class FakeEmbedder:
    model_name = "fake"
    dimensions = 2

    def embed_passages(self, texts):
        return [[1.0, 0.0] for _ in texts]


def _turn(author="someone-else"):
    return ConversationTurn(
        conversation_id="conv-1",
        agent_name="Revisor",
        author_id=author,
        question="¿Cómo se reintenta un pago?",
        answer="Dos veces.",
        sources=[SourceFragment("pagos.md", 2, "Los pagos se reintentan dos veces.", 0.91)],
    )


def test_recorded_turn_takes_author_from_principal_not_from_body():
    store = MemoryConversations()
    principal = RagPrincipal(user_id="user-7", project_id="p1", access_level="read")
    turn = _turn()

    RecordConversationTurn(store, MemoryChunks(), FakeEmbedder())(principal, turn)

    [saved] = store.turns
    assert saved.author_id == "user-7"
    assert saved.sources == turn.sources
    assert saved.agent_name == "Revisor"


def test_recorded_turn_is_indexed_as_searchable_conversation_chunk_with_author():
    chunks = MemoryChunks()
    principal = RagPrincipal(user_id="user-7", project_id="p1", access_level="read")

    RecordConversationTurn(MemoryConversations(), chunks, FakeEmbedder())(principal, _turn())

    [(source_name, indexed)] = chunks.sources.items()
    assert source_name.startswith("conversacion/conv-1/")
    [chunk] = indexed
    assert chunk.kind == CONVERSATION_KIND
    assert chunk.author_id == "user-7"
    assert chunk.agent_name == "Revisor"
    assert "Pregunta: ¿Cómo se reintenta un pago?" in chunk.content
    assert "Respuesta: Dos veces." in chunk.content
