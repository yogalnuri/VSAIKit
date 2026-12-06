import json
import re
import unicodedata
from collections.abc import Mapping, Sequence

SYSTEM_GROUPS = (
    ("Rol y Objetivo", (("role", "Rol"), ("objective", "Objetivo"))),
    ("Reglas y Restricciones", (
        ("context_rule", "Contexto y tratamiento de información faltante"),
        ("style_rule", "Estilo de respuesta"), ("domain_rules", "Reglas de dominio"),
    )),
    ("Formato de Salida Obligatorio", (
        ("technical_summary", "Resumen Técnico"), ("affected_components", "Componentes Afectados"),
        ("estimation", "Desglose de Estimación"), ("risks", "Riesgos y Dependencias"),
    )),
    ("Ejemplo de Referencia (Few-Shot)", (
        ("example_input", "Entrada de ejemplo"), ("example_output", "Salida esperada de ejemplo"),
    )),
)
USER_FIELDS = (
    ("title", "Título"), ("client_description", "Descripción del cliente"),
    ("architecture_context", "Contexto técnico del repositorio / Knowledge"),
)
FIELD_NAMES = tuple(key for _, fields in SYSTEM_GROUPS for key, _ in fields) + (
    "user_instruction", "title", "client_description", "architecture_context",
    "legacy_system", "legacy_user", "legacy_documentation",
)


def _label(value: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFD", value.casefold().strip(": "))
                   if not unicodedata.combining(char))


def _parts(body: str, fields: Sequence[tuple[str, str]]) -> tuple[dict[str, str], str]:
    labels = {_label(label): key for key, label in fields}
    values: dict[str, str] = {}
    remainder: list[str] = []
    current = None
    for line in body.splitlines():
        match = re.match(r"^\s*(?:-\s*|\d+\.\s*)?\*\*(.+?)\*\*:?\s*(.*)$", line)
        if match and _label(match[1]) in labels:
            current = labels[_label(match[1])]
            values[current] = (values.get(current, "") + "\n" + match[2]).strip()
        elif current:
            values[current] = (values[current] + "\n" + line).strip()
        else:
            remainder.append(line)
    return values, "\n".join(remainder).strip()


def adapt_prompt_sections(system: str, user: str, documentation: str = "") -> dict[str, str]:
    values = {key: "" for key in FIELD_NAMES}
    bodies: dict[str, str] = {}
    headings: dict[str, str] = {}
    heading = ""
    for line in system.splitlines():
        if line.startswith("# "):
            heading = _label(line[2:])
            headings[heading] = line
        else:
            bodies[heading] = bodies.get(heading, "") + line + "\n"
    known = {_label(title) for title, _ in SYSTEM_GROUPS}
    values["legacy_system"] = "\n".join(
        (headings.get(title, "") + "\n" + body).strip()
        for title, body in bodies.items() if title not in known
    ).strip()
    role = bodies.get(_label("Rol y Objetivo"), "").strip()
    role_parts, role_remainder = _parts(role, SYSTEM_GROUPS[0][1])
    if role_parts:
        values.update(role_parts)
        if role_remainder:
            values["legacy_system"] += "\n" + role_remainder
    elif "Tu tarea es " in role:
        values["role"], values["objective"] = role.split("Tu tarea es ", 1)
        values["role"] = values["role"].strip()
    else:
        values["role"] = role
    rules = bodies.get(_label("Reglas y Restricciones"), "").strip()
    rule_parts, rule_remainder = _parts(rules, SYSTEM_GROUPS[1][1])
    if rule_parts:
        values.update(rule_parts)
        if rule_remainder:
            values["legacy_system"] += "\n" + rule_remainder
    else:
        bullets = [item.strip() for item in re.split(r"(?m)^-\s+", rules) if item.strip()]
        for key, rule in zip(("context_rule", "style_rule", "domain_rules"), bullets):
            values[key] = rule
        if len(bullets) > 3:
            values["domain_rules"] += "\n" + "\n".join(bullets[3:])
    for title, fields in SYSTEM_GROUPS[2:]:
        parts, remainder = _parts(bodies.get(_label(title), ""), fields)
        values.update(parts)
        if remainder:
            values["legacy_system"] += ("\n\n" if values["legacy_system"] else "") + remainder
    if not known.intersection(bodies):
        values["role"] = system
        values["legacy_system"] = ""
    parts, remainder = _parts(user, USER_FIELDS)
    if parts:
        values["user_instruction"] = remainder
        for key, value in parts.items():
            if value.startswith('"""') and value.endswith('"""'):
                value = value[3:-3].strip()
            values[key] = value
    else:
        values["legacy_user"] = user
    values["legacy_documentation"] = documentation
    return values


def template_variables(text: str) -> list[str]:
    return sorted(set(re.findall(r"\{\{?([A-Za-z_][A-Za-z0-9_]*)\}?\}", text)))


def render_prompt_instructions(sections: Mapping[str, str]) -> tuple[str, str]:
    system: list[str] = []
    for title, fields in SYSTEM_GROUPS:
        content = [f"**{label}:**\n{sections[key]}" for key, label in fields if sections.get(key, "").strip()]
        if content:
            system.append(f"# {title}\n\n" + "\n\n".join(content))
    if sections.get("legacy_system"):
        system.append(sections["legacy_system"])
    user = [sections["user_instruction"]] if sections.get("user_instruction") else []
    user.extend(f"**{label}:**\n{sections[key]}" for key, label in USER_FIELDS if sections.get(key, "").strip())
    if sections.get("legacy_user"):
        user.append(sections["legacy_user"])
    return "\n\n".join(system), "\n\n".join(user)


def render_prompt_document(
    slug: str, version: int, name: str, description: str | None,
    tools: Sequence[str], variables: Sequence[str], sections: Mapping[str, str],
) -> str:
    metadata = {
        "slug": slug, "version": str(version), "name": name, "description": description or "",
        "tools": list(tools), "variables": ["{{" + key + "}}" for key in variables],
    }
    system, user = render_prompt_instructions(sections)
    content = "---\n" + "\n".join(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in metadata.items())
    content += f"\n---\n\n### SYSTEM PROMPT (Instrucciones fijas y reglas)\n\n{system}"
    content += f"\n\n---\n\n### USER PROMPT (Datos dinámicos de entrada)\n\n{user}\n"
    if sections.get("legacy_documentation"):
        content += "\n### Documentación anterior conservada\n\n" + sections["legacy_documentation"]
    return content
