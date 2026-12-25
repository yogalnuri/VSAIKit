import pytest

from app.domain.rag import RagDefinitionError, normalize_rag_name
from app.infrastructure.rag_url import normalize_rag_base_url


def test_rag_base_url_is_trimmed_and_loses_trailing_slash() -> None:
    assert normalize_rag_base_url("  https://rag.example.com:8443/ ") == "https://rag.example.com:8443"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://rag.example.com",
        "http://",
        "http://user:secret@localhost:8765",
        "http://localhost:8765?token=abc",
        "http://localhost:8765/#frag",
        "http://localhost:99999",
    ],
)
def test_rag_base_url_rejects_unsafe_or_invalid_values(url: str) -> None:
    with pytest.raises(RagDefinitionError):
        normalize_rag_base_url(url)


def test_rag_name_collapses_whitespace_and_rejects_blank() -> None:
    assert normalize_rag_name("  Manuales   internos ") == "Manuales internos"
    with pytest.raises(RagDefinitionError):
        normalize_rag_name("   ")
