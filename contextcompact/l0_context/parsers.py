"""Multi-language stdlib signature, heading, import, and ID extractor for L0 Context Engine."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..contracts import SpanRecord

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".cs": "csharp",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".sql": "sql",
    ".ps1": "powershell",
    ".psm1": "powershell",
    ".md": "markdown",
    ".markdown": "markdown",
    ".json": "json",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
}

ID_PATTERN = re.compile(
    r"\b(?:ADR|DEC|REJ|BL|PQ|REQ|RFC|TASK|ISSUE|BUG|D)-\d+(?:\.\d+)*\b"
)

_TS_JS_SYMBOL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
    r"(?:(class|interface|type|enum|function)\s+([A-Za-z_$][A-Za-z0-9_$]*)"
    r"|(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)"
)
_TS_JS_IMPORT_RE = re.compile(
    r"""(?:import\s+[^;]*?from\s+['"]([^'"]+)['"]|import\s+['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\))"""
)

_GO_SYMBOL_RE = re.compile(
    r"^\s*(?:func\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)|type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface))"
)
_GO_IMPORT_RE = re.compile(r'^\s*(?:import\s+)?(?:[A-Za-z_][A-Za-z0-9_]*\s+)?"([^"]+)"')

_RUST_SYMBOL_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]+\))?\s+)?(?:async\s+)?(fn|struct|enum|trait|impl)\s+([A-Za-z_][A-Za-z0-9_<>:]*)"
)
_RUST_USE_RE = re.compile(r"^\s*(?:pub\s+)?(?:use|mod)\s+([A-Za-z0-9_::]+)")

_CS_JAVA_SYMBOL_RE = re.compile(
    r"^\s*(?:public|private|protected|internal|static|abstract|sealed|final|virtual|override|async|\s)+"
    r"(class|interface|struct|record|enum)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_CS_JAVA_METHOD_RE = re.compile(
    r"^\s*(?:public|private|protected|internal)\s+(?:static\s+|async\s+|virtual\s+|override\s+)*"
    r"[A-Za-z0-9_<>\[\],.?]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:\{|$)"
)
_CS_JAVA_IMPORT_RE = re.compile(r"^\s*(?:using|import)\s+([A-Za-z0-9_.*]+)\s*;")

_CPP_SYMBOL_RE = re.compile(
    r"^\s*(?:template\s*<[^>]+>\s*)?(class|struct|enum(?:\s+class)?|namespace)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_CPP_FUNC_RE = re.compile(
    r"^\s*(?:static\s+|inline\s+|virtual\s+|extern\s+)*[A-Za-z_][A-Za-z0-9_:*&<> ]+\s+([A-Za-z_][A-Za-z0-9_:~]*)\s*\([^;]*\)\s*(?:const\s*)?\{"
)
_CPP_INCLUDE_RE = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]')

_SQL_SYMBOL_RE = re.compile(
    r"(?i)^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:VIRTUAL\s+|TEMP\s+|TEMPORARY\s+)?"
    r"(TABLE|VIEW|INDEX|TRIGGER|FUNCTION|PROCEDURE)\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`\[\]]+)"
)

_PS1_SYMBOL_RE = re.compile(
    r"(?i)^\s*(function|filter|class|workflow)\s+([A-Za-z_][A-Za-z0-9_:-]*)"
)
_PS1_IMPORT_RE = re.compile(
    r"""(?i)(?:Import-Module\s+['"]?([^\s'"]+)['"]?|\.\s+['"]?([^\s'"]+\.ps1)['"]?)"""
)

_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*$")
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#\s]+)")


@dataclass
class ParsedFile:
    relPath: str
    kind: str
    language: str
    totalLines: int
    ids: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    spans: list[SpanRecord] = field(default_factory=list)


def detect_language(path: Path | str) -> tuple[str, str]:
    """Return `(kind, language)` where `kind` is `'doc'` or `'code'`."""
    suffix = Path(path).suffix.lower()
    lang = EXTENSION_LANGUAGE_MAP.get(suffix, "text")
    kind = "doc" if lang in ("markdown", "text") else "code"
    return kind, lang


def extract_ids(text: str) -> list[str]:
    """Extract sorted unique architecture/backlog identifiers from text."""
    return sorted(set(ID_PATTERN.findall(text)))


def _make_snippet(lines: list[str], start_line: int, end_line: int, max_chars: int = 320) -> str:
    chunk = "\n".join(lines[max(0, start_line - 1) : min(len(lines), start_line + 4)])
    return chunk[:max_chars].strip()


def _parse_python(rel_path: str, text: str, lines: list[str]) -> tuple[list[SpanRecord], list[str]]:
    spans: list[SpanRecord] = []
    imports: list[str] = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return spans, imports

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            prefix = "." * node.level
            imports.append(f"{prefix}{mod}" if mod else prefix)

    def _visit_body(body: list[ast.stmt], parent_prefix: str = "") -> None:
        for stmt in body:
            if isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                start = getattr(stmt, "lineno", 1)
                end = getattr(stmt, "end_lineno", start) or start
                if isinstance(stmt, ast.ClassDef):
                    sym_kind = "class"
                    sig = f"class {parent_prefix}{stmt.name}"
                else:
                    sym_kind = "async_function" if isinstance(stmt, ast.AsyncFunctionDef) else "function"
                    args = [a.arg for a in stmt.args.args]
                    sig = f"def {parent_prefix}{stmt.name}({', '.join(args)})"
                block_text = "\n".join(lines[start - 1 : end])
                spans.append(
                    SpanRecord(
                        relPath=rel_path,
                        kind="code",
                        language="python",
                        symbolKind=sym_kind,
                        signature=sig,
                        startLine=start,
                        endLine=max(start, end),
                        ids=extract_ids(block_text),
                        imports=[],
                        snippet=_make_snippet(lines, start, end),
                    )
                )
                if isinstance(stmt, ast.ClassDef):
                    _visit_body(stmt.body, parent_prefix=f"{parent_prefix}{stmt.name}.")

    _visit_body(tree.body)
    return spans, sorted(set(imports))


def _parse_markdown(rel_path: str, text: str, lines: list[str]) -> tuple[list[SpanRecord], list[str]]:
    spans: list[SpanRecord] = []
    links: list[str] = []
    headings: list[tuple[int, int, str]] = []
    in_fence = False
    fence_marker = ""

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
                fence_marker = ""
            continue
        if in_fence:
            continue
        for link_match in _MD_LINK_RE.finditer(line):
            target = link_match.group(1).strip()
            if target and not target.startswith(("http://", "https://", "mailto:")):
                links.append(target)
        m = _MD_HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            headings.append((idx, level, title))

    total = max(1, len(lines))
    for i, (start_line, level, title) in enumerate(headings):
        end_line = headings[i + 1][0] - 1 if i + 1 < len(headings) else total
        end_line = max(start_line, end_line)
        block_text = "\n".join(lines[start_line - 1 : end_line])
        spans.append(
            SpanRecord(
                relPath=rel_path,
                kind="doc",
                language="markdown",
                symbolKind=f"h{level}",
                signature=f"{'#' * level} {title}",
                startLine=start_line,
                endLine=end_line,
                ids=extract_ids(block_text),
                imports=[],
                snippet=_make_snippet(lines, start_line, end_line),
            )
        )
    return spans, sorted(set(links))


def _parse_regex_code(
    rel_path: str,
    language: str,
    lines: list[str],
) -> tuple[list[SpanRecord], list[str]]:
    raw_symbols: list[tuple[int, str, str]] = []
    imports: list[str] = []

    for idx, line in enumerate(lines, start=1):
        if language in ("typescript", "javascript"):
            for m in _TS_JS_IMPORT_RE.finditer(line):
                imp = m.group(1) or m.group(2) or m.group(3)
                if imp:
                    imports.append(imp)
            sm = _TS_JS_SYMBOL_RE.match(line)
            if sm:
                kind = sm.group(1) or "function"
                name = sm.group(2) or sm.group(3) or "anonymous"
                raw_symbols.append((idx, kind, line.strip()[:160]))
        elif language == "go":
            im = _GO_IMPORT_RE.match(line)
            if im and not line.strip().startswith("//"):
                imports.append(im.group(1))
            sm = _GO_SYMBOL_RE.match(line)
            if sm:
                kind = "func" if sm.group(1) else "type"
                raw_symbols.append((idx, kind, line.strip()[:160]))
        elif language == "rust":
            um = _RUST_USE_RE.match(line)
            if um:
                imports.append(um.group(1))
            sm = _RUST_SYMBOL_RE.match(line)
            if sm:
                raw_symbols.append((idx, sm.group(1), line.strip()[:160]))
        elif language in ("csharp", "java"):
            im = _CS_JAVA_IMPORT_RE.match(line)
            if im:
                imports.append(im.group(1))
            sm = _CS_JAVA_SYMBOL_RE.match(line)
            if sm:
                raw_symbols.append((idx, sm.group(1), line.strip()[:160]))
            else:
                mm = _CS_JAVA_METHOD_RE.match(line)
                if mm:
                    raw_symbols.append((idx, "method", line.strip()[:160]))
        elif language in ("c", "cpp"):
            im = _CPP_INCLUDE_RE.match(line)
            if im:
                imports.append(im.group(1))
            sm = _CPP_SYMBOL_RE.match(line)
            if sm:
                raw_symbols.append((idx, sm.group(1), line.strip()[:160]))
            else:
                fm = _CPP_FUNC_RE.match(line)
                if fm:
                    raw_symbols.append((idx, "function", line.strip()[:160]))
        elif language == "sql":
            sm = _SQL_SYMBOL_RE.match(line)
            if sm:
                raw_symbols.append((idx, sm.group(1).lower(), line.strip()[:160]))
        elif language == "powershell":
            for pm in _PS1_IMPORT_RE.finditer(line):
                imp = pm.group(1) or pm.group(2)
                if imp:
                    imports.append(imp)
            sm = _PS1_SYMBOL_RE.match(line)
            if sm:
                raw_symbols.append((idx, sm.group(1).lower(), line.strip()[:160]))

    total = max(1, len(lines))
    spans: list[SpanRecord] = []
    for i, (start_line, sym_kind, sig) in enumerate(raw_symbols):
        end_line = raw_symbols[i + 1][0] - 1 if i + 1 < len(raw_symbols) else total
        end_line = max(start_line, end_line)
        block_text = "\n".join(lines[start_line - 1 : end_line])
        spans.append(
            SpanRecord(
                relPath=rel_path,
                kind="code",
                language=language,
                symbolKind=sym_kind,
                signature=sig,
                startLine=start_line,
                endLine=end_line,
                ids=extract_ids(block_text),
                imports=[],
                snippet=_make_snippet(lines, start_line, end_line),
            )
        )
    return spans, sorted(set(imports))


def parse_file_content(rel_path: str, text: str) -> ParsedFile:
    """Parse file text into a `ParsedFile` with language-aware spans, imports, and IDs."""
    norm_rel = rel_path.replace("\\", "/")
    kind, language = detect_language(norm_rel)
    lines = text.splitlines()
    total_lines = len(lines)
    file_ids = extract_ids(text)

    if language == "python":
        spans, imports = _parse_python(norm_rel, text, lines)
    elif language == "markdown":
        spans, imports = _parse_markdown(norm_rel, text, lines)
    elif language in ("typescript", "javascript", "go", "rust", "csharp", "java", "c", "cpp", "sql", "powershell"):
        spans, imports = _parse_regex_code(norm_rel, language, lines)
    else:
        spans, imports = [], []

    if not spans and total_lines > 0:
        first_line = next((ln.strip() for ln in lines if ln.strip()), Path(norm_rel).name)
        spans = [
            SpanRecord(
                relPath=norm_rel,
                kind=kind,
                language=language,
                symbolKind="file",
                signature=first_line[:160],
                startLine=1,
                endLine=total_lines,
                ids=file_ids,
                imports=imports,
                snippet=_make_snippet(lines, 1, total_lines),
            )
        ]

    return ParsedFile(
        relPath=norm_rel,
        kind=kind,
        language=language,
        totalLines=total_lines,
        ids=file_ids,
        imports=imports,
        spans=spans,
    )
