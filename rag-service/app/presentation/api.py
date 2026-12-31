"""HTTP adapter: routes and bearer-token dependencies. Business rules live in the application layer."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.application.console_access import (
    ConsoleAccessError, IdentityUnavailable, InvalidCredentials, NoProjectAccess,
    PasswordChangeRequired, SsoFailed,
)
from app.application.conversations import ConversationTurn, SourceFragment
from app.application.ingestion import EmptyDocument, SourceNotFound
from app.application.knowledge_map import BuildKnowledgeMap
from app.application.use_cases import authorize
from app.domain.access import AccessLevel, RagPrincipal
from app.domain.documents import UnsupportedDocument
from app.domain.errors import RagAuthError

router = APIRouter()
bearer = HTTPBearer(auto_error=False)
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
CONSOLE_COOKIE = "argos_rag_session"
SSO_STATE_COOKIE = "argos_rag_sso"
SSO_STATE_MAX_AGE = 300


def require_principal(required: AccessLevel):
    """Bearer tokens (extension, API) for any level; the console cookie only for reads (no CSRF on writes)."""
    async def dependency(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> RagPrincipal:
        token = credentials.credentials if credentials else None
        if token is None and required == "read":
            token = request.cookies.get(CONSOLE_COOKIE)
        try:
            return authorize(request.app.state.token_verifier, token, required)
        except RagAuthError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    return dependency


CONSOLE_SSO_ERRORS = {
    NoProjectAccess: (status.HTTP_403_FORBIDDEN, "No tienes acceso al proyecto de este RAG."),
    SsoFailed: (status.HTTP_401_UNAUTHORIZED, "El acceso con SSO no es válido o ha caducado."),
    IdentityUnavailable: (status.HTTP_503_SERVICE_UNAVAILABLE, "El backend de Argos no está disponible."),
}
CONSOLE_LOGIN_ERRORS = {
    InvalidCredentials: (status.HTTP_401_UNAUTHORIZED, "Email o contraseña incorrectos."),
    PasswordChangeRequired: (status.HTTP_403_FORBIDDEN, "Debes cambiar la contraseña en Argos antes de entrar."),
    NoProjectAccess: (status.HTTP_403_FORBIDDEN, "No tienes acceso al proyecto de este RAG."),
    IdentityUnavailable: (status.HTTP_503_SERVICE_UNAVAILABLE, "El backend de Argos no está disponible."),
}


class SsoProviderOut(BaseModel):
    id: str
    name: str


class SsoStartIn(BaseModel):
    provider: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$")


@router.get("/v1/console/providers")
def console_providers(request: Request) -> list[SsoProviderOut]:
    try:
        providers = request.app.state.console_sso.providers()
    except ConsoleAccessError as exc:
        status_code, detail = CONSOLE_SSO_ERRORS.get(type(exc), (status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)))
        raise HTTPException(status_code=status_code, detail=detail) from exc
    return [SsoProviderOut(id=provider.id, name=provider.name) for provider in providers]


@router.post("/v1/console/sso/start")
def console_sso_start(body: SsoStartIn, request: Request, response: Response) -> dict[str, str]:
    try:
        started = request.app.state.console_sso.start(body.provider)
    except ConsoleAccessError as exc:
        status_code, detail = CONSOLE_SSO_ERRORS.get(type(exc), (status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)))
        raise HTTPException(status_code=status_code, detail=detail) from exc
    # The PKCE verifier stays in an httpOnly cookie, sent back only to the callback below.
    response.set_cookie(
        SSO_STATE_COOKIE, started.verifier, httponly=True, samesite="lax", max_age=SSO_STATE_MAX_AGE,
        secure=request.app.state.console_cookie_secure, path="/v1/console",
    )
    return {"authorization_url": started.authorization_url}


@router.get("/v1/console/sso/callback")
def console_sso_callback(request: Request, code: str = Query(min_length=1, max_length=4096)) -> RedirectResponse:
    secure = request.app.state.console_cookie_secure
    verifier = request.cookies.get(SSO_STATE_COOKIE)
    if not verifier:
        return _console_redirect("/?sso=expired", secure)
    try:
        session = request.app.state.console_sso.complete(code, verifier)
    except ConsoleAccessError as exc:
        reason = "forbidden" if isinstance(exc, NoProjectAccess) else "error"
        return _console_redirect(f"/?sso={reason}", secure)
    response = _console_redirect("/", secure)
    # Session cookie: lasts until the tab/browser closes or the user logs out.
    response.set_cookie(CONSOLE_COOKIE, session.token, httponly=True, samesite="strict", secure=secure, path="/")
    return response


def _console_redirect(location: str, secure: bool) -> RedirectResponse:
    response = RedirectResponse(location, status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(SSO_STATE_COOKIE, path="/v1/console", samesite="lax", secure=secure)
    return response


class ConsoleLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=512)


@router.post("/v1/console/login", status_code=status.HTTP_204_NO_CONTENT)
def console_login(body: ConsoleLoginIn, request: Request, response: Response) -> None:
    secure = request.app.state.console_cookie_secure
    try:
        session = request.app.state.console_password.login(body.email, body.password)
    except ConsoleAccessError as exc:
        status_code, detail = CONSOLE_LOGIN_ERRORS.get(type(exc), (status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)))
        raise HTTPException(status_code=status_code, detail=detail) from exc
    response.set_cookie(CONSOLE_COOKIE, session.token, httponly=True, samesite="strict", secure=secure, path="/")


@router.post("/v1/console/logout", status_code=status.HTTP_204_NO_CONTENT)
def console_logout(response: Response) -> None:
    response.delete_cookie(CONSOLE_COOKIE, path="/", samesite="strict")


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request) -> dict[str, str]:
    if not request.app.state.model_ready:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Modelo de embeddings no cargado.")
    return {"status": "ready"}


@router.get("/v1/status")
async def rag_status(principal: Annotated[RagPrincipal, Depends(require_principal("read"))]) -> dict[str, str]:
    return {"project_id": principal.project_id, "access_level": principal.access_level}


class DocumentIn(BaseModel):
    source_name: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=5_000_000)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=50)


@router.post("/v1/documents", status_code=status.HTTP_201_CREATED)
def ingest_document(
    body: DocumentIn,
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("write"))],
) -> dict[str, int | str]:
    try:
        chunks = request.app.state.ingest(body.source_name, body.content)
    except (UnsupportedDocument, EmptyDocument) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"source_name": body.source_name, "chunks": chunks}


@router.get("/v1/sources")
def list_sources(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, list[dict]]:
    return {"sources": [{"source_name": s.source_name, "chunks": s.chunks} for s in request.app.state.list_sources()]}


@router.get("/v1/sources/{source_name}")
def read_source(
    source_name: str,
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, object]:
    try:
        chunks = request.app.state.read_source(source_name)
    except SourceNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documento no encontrado.") from exc
    return {
        "source_name": source_name,
        "chunks": [{"chunk_index": c.chunk_index, "content": c.content} for c in chunks],
    }


@router.get("/v1/stats")
def rag_stats(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, int | str]:
    return request.app.state.stats()


@router.get("/v1/activity")
def rag_activity(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, list[dict]]:
    events = request.app.state.recent_activity(limit)
    return {"events": [
        {
            "occurred_at": e.occurred_at.isoformat(),
            "action": e.action,
            "source_name": e.source_name,
            "detail": e.detail,
        }
        for e in events
    ]}


@router.get("/", include_in_schema=False)
def console() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@router.post("/v1/search")
def search(
    body: SearchIn,
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, list[dict]]:
    hits = request.app.state.search(body.query, body.limit)
    return {"results": [
        {
            "source_name": h.source_name,
            "chunk_index": h.chunk_index,
            "content": h.content,
            "score": h.score,
            "kind": h.kind,
            "author_id": h.author_id,
            "agent_name": h.agent_name,
        }
        for h in hits
    ]}


class FragmentIn(BaseModel):
    source_name: str = Field(min_length=1, max_length=255)
    chunk_index: int = Field(ge=0)
    content: str = Field(max_length=10_000)
    score: float


class ConversationTurnIn(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=64)
    agent_name: str = Field(min_length=1, max_length=120)
    question: str = Field(min_length=1, max_length=20_000)
    answer: str = Field(min_length=1, max_length=50_000)
    sources: list[FragmentIn] = Field(default_factory=list, max_length=50)


@router.post("/v1/conversations/turns", status_code=status.HTTP_201_CREATED)
def record_conversation_turn(
    body: ConversationTurnIn,
    request: Request,
    principal: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, str]:
    # Read level is enough: every member records only their own turns, and the author is taken from the token.
    request.app.state.record_turn(principal, ConversationTurn(
        conversation_id=body.conversation_id,
        agent_name=body.agent_name,
        author_id="",
        question=body.question,
        answer=body.answer,
        sources=[SourceFragment(**f.model_dump()) for f in body.sources],
    ))
    return {"status": "recorded"}


@router.get("/v1/conversations")
def list_conversation_turns(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, list[dict]]:
    turns = request.app.state.list_turns(limit)
    return {"turns": [
        {
            "conversation_id": t.conversation_id,
            "agent_name": t.agent_name,
            "author_id": t.author_id,
            "question": t.question,
            "answer": t.answer,
            "sources": [
                {"source_name": s.source_name, "chunk_index": s.chunk_index, "content": s.content, "score": s.score}
                for s in t.sources
            ],
            "occurred_at": t.occurred_at.isoformat() if t.occurred_at else None,
        }
        for t in turns
    ]}


@router.get("/v1/map")
def knowledge_map(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, list[dict]]:
    return request.app.state.knowledge_map()


@router.post("/v1/reindex")
def reindex(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("write"))],
) -> dict[str, int]:
    return {"sources": request.app.state.reindex()}
