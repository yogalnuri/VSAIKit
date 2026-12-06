import json
import re
import unicodedata
from collections.abc import Mapping, Sequence

FIELD_NAMES = (
    "use_case_1", "use_case_2", "exclusions", "references", "assets", "scripts",
    "inspection", "model_generation", "schema_generation", "router_generation",
    "registration", "testing", "validation", "type_quality", "sensitive_quality", "test_quality",
    "legacy_instructions", "legacy_metadata", "legacy_description",
)


def normalize_skill_name(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:64].rstrip("-") or "skill"


def _label(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFD", text.casefold().strip(": "))
                   if not unicodedata.combining(char))


def _scalar(text: str) -> str:
    quoted = re.match(r"^'((?:[^']|'')*)'", text)
    if quoted:
        return quoted[1].replace("''", "'")
    if text.startswith('"'):
        try:
            value, _ = json.JSONDecoder().raw_decode(text)
        except json.JSONDecodeError:
            return text
        return value if isinstance(value, str) else text
    return text.split(" #", 1)[0].strip()


def adapt_skill_document(content: str) -> tuple[dict[str, str], dict[str, str]]:
    metadata: dict[str, str] = {}
    values = {key: "" for key in FIELD_NAMES}
    body = content
    frontmatter_source = ""
    extra_frontmatter = False
    if content.startswith("---"):
        frontmatter = re.match(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", content, re.DOTALL)
        if frontmatter:
            frontmatter_source = frontmatter[0].strip()
            values["legacy_metadata"] = frontmatter_source
            for line in frontmatter[1].splitlines():
                match = re.match(r"^([\w-]+):\s*(.*)$", line)
                if match:
                    metadata[match[1]] = _scalar(match[2])
                if line.strip() and not line.lstrip().startswith("#") and (
                    not match or match[1] not in ("name", "description", "license", "compatibility", "allowed-tools", "model")
                ):
                    extra_frontmatter = True
            body = content[frontmatter.end():]
    groups: dict[str, list[str]] = {}
    heading = ""
    original_headings: dict[str, str] = {}
    for line in body.splitlines():
        if line.startswith("## "):
            heading = _label(line[3:])
            original_headings[heading] = line
        elif line.startswith("# ") and not heading and "title" not in metadata:
            metadata["title"] = line[2:].strip()
        else:
            groups.setdefault(heading, []).append(line)
    activation = groups.pop(_label("Cuándo activar esta Skill"), [])
    cases: list[str] = []
    excluded: list[str] = []
    in_exclusions = False
    for line in activation:
        if line.strip() == "No la utilices si:":
            in_exclusions = True
        elif line.strip() == "Utiliza este procedimiento cuando el usuario solicite:":
            continue
        elif line.strip():
            (excluded if in_exclusions else cases).append(re.sub(r"^\s*-\s*", "", line))
    values["use_case_1"] = cases[0] if cases else ""
    values["use_case_2"] = "\n".join(cases[1:])
    values["exclusions"] = "\n".join(excluded)
    labels = {_label(label): key for key, label in (
        ("references", "Referencias"), ("assets", "Assets / plantillas"), ("scripts", "Scripts"),
        ("inspection", "Inspección previa"), ("model_generation", "Modelo"),
        ("schema_generation", "Esquemas"), ("router_generation", "Router"),
        ("registration", "Registro"), ("testing", "Testing"), ("validation", "Validación"),
        ("type_quality", "Tipos y validaciones"), ("sensitive_quality", "Campos sensibles"),
        ("test_quality", "Resultado de tests"),
    )}
    leftovers: list[str] = []
    for title in ("Recursos incluidos en esta carpeta", "Procedimiento Paso a Paso", "Criterios de Calidad (Checklist final)"):
        lines = groups.pop(_label(title), [])
        current = None
        generation = False
        generation_index = 0
        quality_index = 0
        for line in lines:
            if not line.strip() or line.strip() in (
                "Sigue esta secuencia exacta:",
                "Antes de escribir código, consulta los archivos auxiliares de esta skill si aplican:",
            ):
                continue
            match = re.match(r"^\s*(?:-\s*(?:\[[ xX]\]\s*)?|\d+\.\s*)?\*\*(.+?)\*\*:?\s*(.*)$", line)
            if match and _label(match[1]) == _label("Generación de capas"):
                generation = True
                current = None
                if match[2]:
                    leftovers.append(match[2])
                continue
            if match and _label(match[1]) in labels:
                current = labels[_label(match[1])]
                generation = False
                values[current] = (values[current] + "\n" + match[2]).strip()
            elif title.startswith("Recursos") and re.match(r"^\s*-\s*`?(references|assets|scripts)/", line):
                resource = re.search(r"(references|assets|scripts)/", line)
                current = resource[1]
                values[current] = (values[current] + "\n" + re.sub(r"^\s*-\s*", "", line)).strip()
            elif generation and re.match(r"^\s*-\s+", line) and generation_index < 3:
                current = ("model_generation", "schema_generation", "router_generation")[generation_index]
                generation_index += 1
                values[current] = re.sub(r"^\s*-\s*", "", line)
            elif title.startswith("Criterios") and re.match(r"^\s*-\s*\[[ xX]\]", line) and quality_index < 3:
                current = ("type_quality", "sensitive_quality", "test_quality")[quality_index]
                quality_index += 1
                values[current] = re.sub(r"^\s*-\s*\[[ xX]\]\s*", "", line)
            elif current:
                values[current] += "\n" + line
            else:
                leftovers.append(line)
    for title, key in (
        ("Contenido anterior conservado", "legacy_instructions"),
        ("Metadatos anteriores conservados", "legacy_metadata"),
        ("Descripción anterior conservada", "legacy_description"),
    ):
        if _label(title) in groups:
            values[key] = "\n".join(groups.pop(_label(title))).strip()
            if key == "legacy_metadata" and extra_frontmatter and frontmatter_source not in values[key]:
                values[key] = "\n".join(filter(None, (values[key], frontmatter_source)))
    for heading, lines in groups.items():
        if any(line.strip() for line in lines):
            leftovers.extend([original_headings.get(heading, ""), *lines])
    values["legacy_instructions"] = "\n".join(filter(None, (
        values["legacy_instructions"], "\n".join(leftovers).strip(),
    )))
    return metadata, values


def render_skill_document(
    name: str, description: str | None, title: str, license: str, compatibility: str,
    _legacy_model: str, tools: Sequence[str], sections: Mapping[str, str],
) -> str:
    # Keep the positional slot for previously applied migrations; never emit a model.
    metadata = {
        "name": name, "description": description or "", "license": license,
        "compatibility": compatibility, "allowed-tools": " ".join(tools),
    }
    lines = ["---", *(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in metadata.items()),
             "---", "", "# " + (title or name), "", "## Cuándo activar esta Skill",
             "Utiliza este procedimiento cuando el usuario solicite:"]
    lines.extend("- " + sections[key] for key in ("use_case_1", "use_case_2") if sections.get(key))
    lines.extend(("", "No la utilices si:", sections.get("exclusions", ""),
                  "", "## Recursos incluidos en esta carpeta",
                  "Antes de escribir código, consulta los archivos auxiliares de esta skill si aplican:"))
    for key, label in (("references", "Referencias"), ("assets", "Assets / plantillas"), ("scripts", "Scripts")):
        if sections.get(key):
            lines.extend((f"- **{label}:**", sections[key]))
    lines.extend(("", "## Procedimiento Paso a Paso", "Sigue esta secuencia exacta:",
                  "1. **Inspección previa:**", sections.get("inspection", ""), "2. **Generación de capas:**"))
    for key, label in (("model_generation", "Modelo"), ("schema_generation", "Esquemas"), ("router_generation", "Router")):
        if sections.get(key):
            lines.extend((f"   - **{label}:**", sections[key]))
    for number, key, label in ((3, "registration", "Registro"), (4, "testing", "Testing"), (5, "validation", "Validación")):
        lines.extend((f"{number}. **{label}:**", sections.get(key, "")))
    lines.extend(("", "## Criterios de Calidad (Checklist final)"))
    for key, label in (("type_quality", "Tipos y validaciones"), ("sensitive_quality", "Campos sensibles"), ("test_quality", "Resultado de tests")):
        if sections.get(key):
            lines.extend((f"- [ ] **{label}:**", sections[key]))
    for key, title in (("legacy_instructions", "Contenido anterior conservado"),
                       ("legacy_metadata", "Metadatos anteriores conservados"),
                       ("legacy_description", "Descripción anterior conservada")):
        if sections.get(key):
            lines.extend(("", "## " + title, sections[key]))
    return "\n".join(lines) + "\n"
