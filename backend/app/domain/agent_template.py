import json
import re
import unicodedata
from collections.abc import Mapping, Sequence

SECTION_FIELDS = (
    ("1. Rol y Especialidad", (("technical_role", "Rol técnico"), ("objective", "Objetivo principal"))),
    ("2. Contexto del Proyecto y Convenciones", (
        ("stack", "Stack principal"), ("architecture", "Arquitectura"),
        ("standards", "Estándares obligatorios"),
    )),
    ("3. Flujo de Trabajo (Workflow)", (
        ("analysis", "Análisis"), ("planning", "Planificación"),
        ("implementation", "Implementación"), ("verification", "Verificación"),
    )),
    ("4. Reglas y Guardrails (Límites)", (
        ("do", "Hacer"), ("dont", "No hacer"), ("human_in_the_loop", "Human-in-the-Loop"),
    )),
    ("5. Formato de Respuesta", (
        ("change_summary", "Resumen de cambios"),
        ("verification_results", "Resultado de verificación"), ("next_steps", "Siguientes pasos"),
    )),
)
FIELD_NAMES = tuple(key for _, fields in SECTION_FIELDS for key, _ in fields) + ("legacy_instructions",)


def _label(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFD", text.casefold().strip(": "))
        if not unicodedata.combining(char)
    )


def adapt_legacy_template(content: str, role: str, description: str | None) -> dict[str, str]:
    values = {key: "" for key in FIELD_NAMES}
    labels = {_label(label): key for _, fields in SECTION_FIELDS for key, label in fields}
    section = 0
    current = None
    leftovers: list[str] = []
    for line in content.splitlines():
        heading = re.match(r"^##\s+([1-5])\.\s+", line)
        if heading:
            section = int(heading[1])
            current = None
            continue
        match = re.match(r"^\s*(?:-\s*|\d+\.\s*)?\*\*(.+?)\*\*:?\s*(.*)$", line)
        if match and _label(match[1]) in labels:
            current = labels[_label(match[1])]
            values[current] = (values[current] + "\n" + match[2]).strip()
        elif current:
            values[current] = (values[current] + "\n" + line).strip()
        elif section == 1 and line.strip():
            values["technical_role"] = (values["technical_role"] + "\n" + line).strip()
        elif line.strip():
            leftovers.append(line)
    paragraph = values["technical_role"]
    if "Tu objetivo principal es " in paragraph and not values["objective"]:
        values["technical_role"], values["objective"] = paragraph.split("Tu objetivo principal es ", 1)
        values["technical_role"] = values["technical_role"].strip()
    values["technical_role"] = values["technical_role"] or role
    values["objective"] = values["objective"] or description or ""
    values["legacy_instructions"] = "\n".join(leftovers)
    return values


def render_agent_template(
    name: str, description: str | None, model: str, tools: Sequence[str],
    sections: Mapping[str, str],
) -> str:
    lines = [
        "---", f"name: {json.dumps(name, ensure_ascii=False)}",
        f"description: {json.dumps(description or '', ensure_ascii=False)}",
        f"model: {json.dumps(model, ensure_ascii=False)}",
        f"tools: {json.dumps(list(tools), ensure_ascii=False)}", "---", "", f"# {name}",
    ]
    for title, fields in SECTION_FIELDS:
        lines.extend(("", f"## {title}"))
        for key, label in fields:
            lines.extend(("", f"**{label}:**", sections.get(key, "")))
    if sections.get("legacy_instructions"):
        lines.extend(("", "## Contenido anterior conservado", sections["legacy_instructions"]))
    return "\n".join(lines) + "\n"
