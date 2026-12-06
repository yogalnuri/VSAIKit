from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash
from app.models import AgentConfig, LLMModelConfig, MCPServerConfig, PromptTemplate, User
from app.services.agent_templates import synchronize_template
from app.services.agent_versions import snapshot_version
from app.services.prompt_templates import snapshot_prompt, synchronize_prompt

SEED_LOCK_ID = 7821301004
DEMO_EMAIL = "demo@tfm-ai.dev"
DEMO_PASSWORD = "DemoTFM2026!"


async def run_seed(session: AsyncSession) -> None:
    """Initialize demo data once in the caller's transaction."""
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SEED_LOCK_ID})

    user = await session.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is not None:
        return
    password_hash = get_password_hash(DEMO_PASSWORD)
    session.add(
        User(email=DEMO_EMAIL, hashed_password=password_hash, full_name="Usuario Demo TFM")
    )

    model_specs = [
        ("Groq Llama 3.3 70B (Rápido)", "groq", "groq/llama-3.3-70b-versatile", 0.1, True),
        ("Gemini 2.5 Flash (Contexto Largo)", "gemini", "gemini/gemini-2.5-flash", 0.2, False),
        ("Ollama Qwen 2.5 Coder (Local)", "ollama", "ollama/qwen2.5-coder:7b", 0.1, False),
    ]
    models: dict[str, LLMModelConfig] = {}
    for name, provider, identifier, temperature, is_default in model_specs:
        model = await session.scalar(select(LLMModelConfig).where(LLMModelConfig.name == name))
        if model is None:
            model = LLMModelConfig(
                name=name,
                provider=provider,
                model_identifier=identifier,
                temperature=temperature,
                is_default=is_default,
            )
            session.add(model)
        models[provider] = model

    prompt_specs = [
        (
            "router-triage",
            "Clasifica el ticket como INCIDENCIA, REQUERIMIENTO o CONSULTA y explica brevemente el motivo.",
            "Clasifica el siguiente ticket:\n{ticket}",
        ),
        (
            "knowledge-summarizer",
            "Resume la documentación técnica y extrae las restricciones relevantes.",
            "Analiza la siguiente documentación:\n{documentation}",
        ),
        (
            "architect-estimator",
            "Genera un diseño técnico con un diagrama Mermaid y una tabla de estimación horaria.",
            "Diseña y estima la siguiente solicitud:\n{ticket}",
        ),
        (
            "developer-coder",
            "Propón parches de código limpios y tests unitarios para verificar los cambios.",
            "Implementa la siguiente solicitud:\n{ticket}",
        ),
    ]
    prompts: dict[str, PromptTemplate] = {}
    for slug, system_prompt, user_template in prompt_specs:
        result = await session.execute(
            select(PromptTemplate).where(PromptTemplate.slug == slug)
            .order_by(PromptTemplate.version.desc()).limit(1)
        )
        prompt = result.scalar_one_or_none()
        if prompt is None:
            prompt = PromptTemplate(
                slug=slug,
                version=1,
                system_prompt=system_prompt,
                user_prompt_template=user_template,
                is_active=True,
                is_draft=False,
            )
            await synchronize_prompt(session, prompt, legacy=True, infer_variables=True)
            session.add(prompt)
            await session.flush()
            snapshot_prompt(session, prompt)
        prompts[slug] = prompt

    mcp_name = "Filesystem Workspace MCP"
    server = await session.scalar(select(MCPServerConfig).where(MCPServerConfig.name == mcp_name))
    if server is None:
        session.add(
            MCPServerConfig(
                name=mcp_name,
                transport_type="stdio",
                command_or_url="npx",
                args_json=["-y", "@modelcontextprotocol/server-filesystem", "/workspace"],
                is_active=True,
            )
        )

    await session.flush()
    agent_specs = [
        ("Agente Router / Triaje", "router", "router-triage", False),
        ("Agente Knowledge & Docs", "knowledge", "knowledge-summarizer", False),
        ("Agente Arquitecto & Estimador", "architect", "architect-estimator", True),
        ("Agente Developer & QA", "developer", "developer-coder", True),
    ]
    for name, role, prompt_slug, requires_approval in agent_specs:
        agent = await session.scalar(select(AgentConfig).where(AgentConfig.name == name))
        if agent is None:
            agent = AgentConfig(
                name=name,
                role=role,
                llm_model_id=models["groq"].id,
                prompt_id=prompts[prompt_slug].id,
                requires_approval=requires_approval,
            )
            await synchronize_template(session, agent)
            session.add(agent)
            await session.flush()
            snapshot_version(session, agent)
    await session.flush()
