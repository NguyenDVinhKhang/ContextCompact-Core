"""Multi-language stdlib signature, heading, import, and ID extractor for L0 Context Engine."""

from __future__ import annotations

import ast
import bisect
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..contracts import SpanRecord
from .declarations import Declaration, SourceMap, javascript_declarations
from .lexical import lexical_view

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
    r"^\s*(?:func\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]+\]\s*)?\("
    r"|type\s+([A-Za-z_][A-Za-z0-9_]*)\b)"
)
_GO_INTERFACE_METHOD_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_GO_IMPORT_RE = re.compile(r'^\s*(?:import\s+)?(?:[A-Za-z_][A-Za-z0-9_]*\s+)?"([^"]+)"')

_RUST_SYMBOL_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]+\))?\s+)?(?:(?:async|unsafe|const|extern)\s+)*"
    r"(fn|struct|enum|trait|type|union|impl)(?:\s*<[^{};\r\n]+>)?\s+([A-Za-z_][A-Za-z0-9_<>:]*)"
)
_RUST_USE_RE = re.compile(r"^\s*(?:pub\s+)?(?:use|mod)\s+([A-Za-z0-9_::]+)")

_CS_JAVA_MODIFIERS = r"(?:(?:public|private|protected|internal|static|abstract|sealed|final|virtual|override|async|partial|new|strictfp|synchronized|native|unsafe|extern|readonly|file|default)\s+)*"
_CS_JAVA_SYMBOL_RE = re.compile(
    r"^\s*" + _CS_JAVA_MODIFIERS + r"(class|interface|struct|record|enum)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_CS_JAVA_METHOD_RE = re.compile(
    r"^\s*" + _CS_JAVA_MODIFIERS
    + r"(?:<[^;\r\n]+>\s+)?([A-Za-z_][\w.]*)(?:\s*<[^;\r\n]+>)?(?:\[\]|\?)*\s+([A-Za-z_][\w]*)(?:\s*<[^;\r\n]+>)?\s*\("
)
_CS_JAVA_NON_TYPES = frozenset({
    "return", "throw", "new", "if", "while", "for", "foreach", "switch", "catch",
    "using", "lock", "await", "yield", "case", "else", "do", "assert",
})
_CS_JAVA_CTOR_RE = re.compile(r"^\s*" + _CS_JAVA_MODIFIERS + r"([A-Za-z_][\w]*)\s*\(")
_CS_JAVA_IMPORT_RE = re.compile(r"^\s*(?:using|import)\s+([A-Za-z0-9_.*]+)\s*;")

_CPP_SYMBOL_RE = re.compile(
    r"^\s*(?:template\s*<[^>]+>\s*)?(class|struct|enum(?:\s+class)?|namespace)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_CPP_FUNC_RE = re.compile(
    r"^\s*(?:static\s+|inline\s+|virtual\s+|extern\s+|constexpr\s+|consteval\s+)*[A-Za-z_][A-Za-z0-9_:*&<> ,\[\]]*\s+([A-Za-z_][A-Za-z0-9_:~]*)\s*\([^;]*\)\s*(?:(?:const|noexcept|override|final)\s+)*(?:->\s*[^;{}]+)?\s*\{"
)
_CPP_INCLUDE_RE = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]')

_SQL_SYMBOL_RE = re.compile(
    r"(?im)^[ \t]*CREATE\s+(?:OR\s+(?:REPLACE|ALTER)\s+)?(?:VIRTUAL\s+|TEMP\s+|TEMPORARY\s+|MATERIALIZED\s+)?"
    r"(TABLE|VIEW|INDEX|TRIGGER|FUNCTION|PROCEDURE)\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    r"([A-Za-z0-9_.\"\x60\[\]]+)"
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
    chunk = "\n".join(lines[max(0, start_line - 1) : min(len(lines), end_line, start_line + 4)])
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
                if isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    _visit_body(stmt.body, parent_prefix=f"{parent_prefix}{stmt.name}.")
            else:
                # Functions/classes may be conditionally defined at module or
                # local scope (try/except, if, match, with, loops).
                for child in ast.iter_child_nodes(stmt):
                    if isinstance(child, ast.stmt):
                        _visit_body([child], parent_prefix)
                    elif isinstance(child, (ast.ExceptHandler, ast.match_case)):
                        _visit_body(child.body, parent_prefix)

    _visit_body(tree.body)
    return spans, sorted(set(imports))


def _parse_markdown(rel_path: str, text: str, lines: list[str]) -> tuple[list[SpanRecord], list[str]]:
    spans: list[SpanRecord] = []
    links: list[str] = []
    headings: list[tuple[int, int, str]] = []
    fence_marker = ""

    for idx, line in enumerate(lines, start=1):
        # Fenced code blocks use a matching marker character and a closing
        # run at least as long as the opener. Shorter runs and nonempty
        # info strings cannot close an open block.
        fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence_marker:
            if fence and fence.group(1)[0] == fence_marker[0] and len(fence.group(1)) >= len(fence_marker) and not fence.group(2).strip():
                fence_marker = ""
            continue
        if fence and (fence.group(1)[0] == "~" or "`" not in fence.group(2)):
            fence_marker = fence.group(1)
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
    source = "\n".join(lines)
    view = lexical_view(source, language)
    smap = SourceMap(source, view.code)
    masked_lines = view.code.split("\n")
    uncommented_lines = view.no_comments.split("\n")
    candidates: list[tuple[int, int, str, str, str | None]] = []
    imports: list[str] = []
    js = language in ("typescript", "javascript")

    def append(idx: int, kind: str, original: str, masked: str, name: str | None = None) -> None:
        offset = len(masked) - len(masked.lstrip())
        signature = original[offset:].strip()[:160]
        if signature:
            candidates.append((idx, smap.starts[idx - 1] + offset, kind, signature, name))

    pending_template: tuple[int, int, int, int] | None = None
    for idx, line in enumerate(lines, start=1):
        masked = masked_lines[idx - 1]
        visible = uncommented_lines[idx - 1]
        if js:
            for m in _TS_JS_IMPORT_RE.finditer(visible):
                token = masked[m.start():m.start() + 7]
                if not re.match(r"(?:import|require)\b", token):
                    continue
                imp = m.group(1) or m.group(2) or m.group(3)
                if imp:
                    imports.append(imp)
        elif language == "go":
            im = _GO_IMPORT_RE.match(visible)
            if im:
                quote = visible.find('"', im.start())
                if quote >= 0 and smap.starts[idx - 1] + quote in view.literal_starts:
                    imports.append(im.group(1))
            match = _GO_SYMBOL_RE.match(masked)
            if match:
                append(idx, "func" if match.group(1) else "type", line, masked, match.group(2))
        elif language == "rust":
            um = _RUST_USE_RE.match(masked)
            if um:
                imports.append(um.group(1))
            match = _RUST_SYMBOL_RE.match(masked)
            if match:
                append(idx, match.group(1), line, masked)
        elif language in ("csharp", "java"):
            im = _CS_JAVA_IMPORT_RE.match(masked)
            if im:
                imports.append(im.group(1))
            match = _CS_JAVA_SYMBOL_RE.match(masked)
            if match:
                append(idx, match.group(1), line, masked, match.group(2))
            else:
                method = _CS_JAVA_METHOD_RE.match(masked)
                if method and method.group(1) not in _CS_JAVA_NON_TYPES:
                    append(idx, "method", line, masked)
        elif language in ("c", "cpp"):
            im = _CPP_INCLUDE_RE.match(visible)
            if im and masked.lstrip().startswith("#include"):
                imports.append(im.group(1))
            declaration_text = masked
            prefix = pending_template
            template = re.match(r"^\s*template\s*<", masked) if language == "cpp" else None
            if template:
                off = smap.starts[idx - 1] + len(masked) - len(masked.lstrip())
                opening = smap.starts[idx - 1] + template.end() - 1
                close = smap.pair(opening, "<", ">", smap.header_limit(off))
                if close is not None:
                    prefix = (idx, off, smap.line(close), close)
                    pending_template = prefix
                    if smap.line(close) > idx:
                        continue
                    declaration_text = view.code[close + 1:smap.line_end(close)]
            elif prefix and idx < prefix[2]:
                continue
            elif prefix and idx == prefix[2]:
                # Last physical line of a multi-line template prefix: verify
                # there is a declaration after the closing angle bracket.
                close = prefix[3]
                declaration_text = view.code[close + 1:smap.line_end(close)] if close >= 0 else ""
            if not declaration_text.strip():
                continue
            match = _CPP_SYMBOL_RE.match(declaration_text)
            fm = _CPP_FUNC_RE.match(declaration_text) if not match else None
            if match or fm:
                kind = match.group(1) if match else "function"
                if prefix:
                    row, off, _, _ = prefix
                    signature = smap.signature(off, smap.line_end(smap.starts[idx - 1]))
                    candidates.append((row, off, kind, signature, None))
                else:
                    append(idx, kind, line, masked)
                pending_template = None
            else:
                # A nondeclaration cancels a pending prefix; do not attach a
                # template header to an unrelated later symbol.
                pending_template = None
        elif language == "powershell":
            for pm in _PS1_IMPORT_RE.finditer(visible):
                if not masked[pm.start():pm.start() + 1].strip():
                    continue
                imp = pm.group(1) or pm.group(2)
                if imp:
                    imports.append(imp)
            match = _PS1_SYMBOL_RE.match(masked)
            if match:
                append(idx, match.group(1).lower(), line, masked, match.group(2))

    # Multiline DDL retains the CREATE line as the declaration start.
    if language == "sql":
        for match in _SQL_SYMBOL_RE.finditer(view.no_comments):
            offset = match.start() + len(match.group()) - len(match.group().lstrip())
            if not re.match(r"(?i)CREATE\b", view.code[offset:offset + 7]):
                continue
            header_end = max(match.end(), smap.line_end(match.end() - 1))
            candidates.append((smap.line(offset), offset, match.group(1).lower(),
                               smap.signature(offset, header_end), None))

    declarations = javascript_declarations(smap) if js else []
    # Use balanced lexical brace extents where available. A fallback range
    # remains heuristic for unbalanced syntax or declarations without bodies.
    for i, (start, offset, kind, sig, name) in enumerate(candidates):
        next_offset = candidates[i + 1][1] if i + 1 < len(candidates) else len(source)
        end = None
        if language == "sql":
            if kind in {"table", "view", "index"}:
                stop = view.code.find(";", offset, next_offset)
                if stop >= 0:
                    end = smap.line(stop)
        else:
            opener = smap.body_open(offset, next_offset)
            end = smap.extent(opener)
            if end is None and masked_lines[start - 1].rstrip().endswith(";"):
                end = start
        declarations.append(Declaration(start, kind, sig, end))

    # Go interface members have no 'func' keyword. Restrict recognition to
    # the direct lexical body of a named interface (never arbitrary calls).
    if language == "go":
        for i, (start, offset, kind, sig, name) in enumerate(candidates):
            if kind != "type" or not name:
                continue
            limit = candidates[i + 1][1] if i + 1 < len(candidates) else len(source)
            opener = smap.body_open(offset, limit)
            if opener is None or opener not in smap.pairs:
                continue
            if not re.search(r"\binterface\s*$", view.code[offset:opener]):
                continue
            closer = smap.pairs[opener]
            depth = smap.depth(opener + 1)
            for row in range(smap.line(opener) + 1, smap.line(closer) + 1):
                match = _GO_INTERFACE_METHOD_RE.match(masked_lines[row - 1])
                if not match:
                    continue
                off = smap.starts[row - 1] + match.start(1)
                if smap.depth(off) != depth:
                    continue
                param_open = smap.starts[row - 1] + match.end() - 1
                close_params = smap.pair(param_open, "(", ")", closer)
                if close_params is None:
                    continue
                end_offset = smap.line_end(close_params)
                declarations.append(Declaration(row, "method", smap.signature(off, end_offset), smap.line(close_params)))

    # PowerShell class methods have a return type in brackets (or are
    # constructors named after the class). Restrict to direct class members.
    if language == "powershell":
        member = re.compile(r"(?i)^\s*(?:(?:static|hidden)\s+)*(?:\[([^\]\r\n]+)\]\s*)?([A-Za-z_][\w-]*)\s*\(")
        for i, (start, offset, kind, sig, name) in enumerate(candidates):
            if kind != "class" or not name:
                continue
            limit = candidates[i + 1][1] if i + 1 < len(candidates) else len(source)
            opener = smap.body_open(offset, limit)
            if opener is None or opener not in smap.pairs:
                continue
            closer = smap.pairs[opener]
            depth = smap.depth(opener + 1)
            for row in range(smap.line(opener) + 1, smap.line(closer) + 1):
                match = member.match(masked_lines[row - 1])
                if not match or (not match.group(1) and match.group(2).casefold() != name.casefold()):
                    continue
                off = smap.starts[row - 1] + match.start(2)
                if smap.depth(off) != depth:
                    continue
                body = smap.body_open(off, closer)
                end = smap.extent(body)
                if end is not None:
                    declarations.append(Declaration(row, "method", lines[row - 1].strip()[:160], end))

    # A constructor without an explicit return type is a method only when
    # it names its enclosing Java/C# type and occurs directly in that body.
    if language in ("csharp", "java"):
        for i, (start, offset, kind, sig, name) in enumerate(candidates):
            if kind not in {"class", "struct", "record"} or not name:
                continue
            limit = candidates[i + 1][1] if i + 1 < len(candidates) else len(source)
            opener = smap.body_open(offset, limit)
            if opener is None or opener not in smap.pairs:
                continue
            closer = smap.pairs[opener]
            depth = smap.depth(opener + 1)
            for row in range(smap.line(opener) + 1, smap.line(closer) + 1):
                m = _CS_JAVA_CTOR_RE.match(masked_lines[row - 1])
                if not m or m.group(1) != name:
                    continue
                off = smap.starts[row - 1] + m.start(1)
                if smap.depth(off) != depth:
                    continue
                body = smap.body_open(off, closer)
                end = smap.extent(body)
                if end is not None:
                    declarations.append(Declaration(row, "method", lines[row - 1].strip()[:160], end))

    declarations = sorted(set(declarations), key=lambda d: (d.start, d.kind, d.signature))
    total = max(1, len(lines))
    spans: list[SpanRecord] = []
    # Compute next distinct declaration line once, including ties, and
    # index IDs once rather than copying every potentially overlapping body.
    distinct = sorted({d.start for d in declarations})
    fallback_by_start = {start: distinct[i + 1] - 1 if i + 1 < len(distinct) else total
                         for i, start in enumerate(distinct)}
    id_lines: list[int] = []
    id_values: list[str] = []
    for row, line in enumerate(lines, 1):
        for match in ID_PATTERN.finditer(line):
            id_lines.append(row)
            id_values.append(match.group())
    for decl in declarations:
        fallback = fallback_by_start[decl.start]
        end_line = max(decl.start, min(total, decl.end if decl.end is not None else fallback))
        lo = bisect.bisect_left(id_lines, decl.start)
        hi = bisect.bisect_right(id_lines, end_line)
        spans.append(
            SpanRecord(
                relPath=rel_path,
                kind="code",
                language=language,
                symbolKind=decl.kind,
                signature=decl.signature,
                startLine=decl.start,
                endLine=end_line,
                ids=sorted(set(id_values[lo:hi])),
                imports=[],
                snippet=_make_snippet(lines, decl.start, end_line),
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
