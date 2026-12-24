"""Small position-based declaration helpers (heuristic, not a full grammar)."""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Declaration:
    start: int
    kind: str
    signature: str
    end: int | None = None  # inclusive source line, when a balanced extent is known


class SourceMap:
    """Map offsets in a lexically masked source to original logical lines."""

    def __init__(self, source: str, masked: str):
        self.source = source
        self.masked = masked
        self.starts = [0] + [i + 1 for i, ch in enumerate(masked) if ch == "\n"]
        self.pairs: dict[int, int] = {}
        stack: list[int] = []
        self.brace_positions: list[int] = []
        self.brace_depths: list[int] = []
        self.candidates: list[int] = list(self.starts)
        for i, ch in enumerate(masked):
            if ch == "{":
                stack.append(i)
            elif ch == "}":
                if stack:
                    self.pairs[stack.pop()] = i
            elif ch != ";":
                continue
            self.candidates.append(i + 1)
            if ch in "{}":
                self.brace_positions.append(i)
                self.brace_depths.append(len(stack))
        self.candidates = sorted(set(self.candidates))

    def line(self, pos: int) -> int:
        return bisect.bisect_right(self.starts, max(0, pos))

    def depth(self, pos: int) -> int:
        i = bisect.bisect_left(self.brace_positions, pos) - 1
        return self.brace_depths[i] if i >= 0 else 0

    def skip_space(self, pos: int, limit: int) -> int:
        while pos < limit and self.masked[pos].isspace():
            pos += 1
        return pos

    def line_end(self, pos: int) -> int:
        line = self.line(pos)
        return self.starts[line] - 1 if line < len(self.starts) else len(self.masked)

    def signature(self, start: int, end: int) -> str:
        # Preserve original characters, normalize multiline header whitespace.
        return " ".join(self.source[start:end].split())[:160]

    def header_limit(self, pos: int, limit: int | None = None) -> int:
        line = self.line(pos)
        end = self.starts[line + 32] if line + 32 < len(self.starts) else len(self.masked)
        return min(pos + 8192, end, limit if limit is not None else len(self.masked))

    def pair(self, pos: int, left: str, right: str, limit: int) -> int | None:
        if pos >= limit or self.masked[pos] != left:
            return None
        depth = 1
        for i in range(pos + 1, limit):
            if self.masked[i] == left:
                depth += 1
            elif self.masked[i] == right:
                depth -= 1
                if depth == 0:
                    return i
        return None

    def body_open(self, pos: int, limit: int | None = None, *, angle: bool = False) -> int | None:
        """Find a top-level body opener in a bounded declaration header."""
        limit = self.header_limit(pos, limit)
        parens = brackets = angles = 0
        for i in range(pos, limit):
            ch = self.masked[i]
            if ch == "(":
                parens += 1
            elif ch == ")" and parens:
                parens -= 1
            elif ch == "[":
                brackets += 1
            elif ch == "]" and brackets:
                brackets -= 1
            elif angle and ch == "<":
                angles += 1
            elif angle and ch == ">" and angles:
                angles -= 1
            elif not parens and not brackets and not angles:
                if ch == "{":
                    return i
                if ch in ";}":
                    return None
        return None

    def extent(self, opener: int | None) -> int | None:
        return self.line(self.pairs[opener]) if opener is not None and opener in self.pairs else None


_JS_DECL = re.compile(
    r"(?m)^[ \t]*(?:(?:export|default|declare|abstract|async)\s+)*"
    r"(?:(?P<typekind>class|interface|type|enum)\s+(?P<type>[A-Za-z_$][\w$]*)"
    r"|(?P<function>function)\b\s*\*?\s*(?P<func>[A-Za-z_$][\w$]*))"
)
_JS_VAR = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)"
    r"(?:[ \t]*:[^=\r\n]+)?[ \t]*=[ \t]*"
)
_JS_EXPORTED_VAR = re.compile(
    r"(?m)^[ \t]*export\s+(?:declare\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\b"
)
_JS_METHOD = re.compile(
    r"(?:(?:public|protected|private|static|async|abstract|override|readonly|get|set|accessor|declare)\s+)*"
    r"(?:\*\s*)?(?P<name>\#?[A-Za-z_$][\w$]*)\s*(?:\?\s*)?"
)
_JS_RESERVED = {"if", "while", "for", "switch", "catch", "return", "throw", "new", "super", "await"}


def _return_terminal(
    sm: SourceMap, pos: int, limit: int,
) -> tuple[int, str] | None:
    """Find a body/semicolon after optional TS return type, skipping type literals."""
    text = sm.masked
    i = sm.skip_space(pos, limit)
    if i >= limit:
        return None
    if text[i] != ":":
        if text[i] in "{;":
            return i, text[i]
        return None
    i += 1
    first = sm.skip_space(i, limit)
    i = first
    parens = brackets = angles = 0
    before = ""
    while i < limit:
        ch = text[i]
        if ch == "(":
            parens += 1
        elif ch == ")" and parens:
            parens -= 1
        elif ch == "[":
            brackets += 1
        elif ch == "]" and brackets:
            brackets -= 1
        elif ch == "<":
            angles += 1
        elif ch == ">" and angles:
            angles -= 1
        elif not parens and not brackets and not angles:
            if ch == "{":
                # TS object return type at beginning of the type expression
                # or after a union/intersection separator is not the body.
                if i == first or before in {"|", "&"}:
                    close = sm.pairs.get(i)
                    if close is None or close >= limit:
                        return None
                    before, i = "}", close + 1
                    continue
                return i, "{"
            if ch == ";":
                return i, ";"
            if ch == "}":
                return None
            # A bodyless interface/abstract method can omit ';'. Do not
            # consume a new declaration on the next physical line.
            if ch == "\n" and i > first:
                next_pos = sm.skip_space(i + 1, limit)
                if next_pos >= limit or text[next_pos] != "{":
                    return i, "\n"
        if not ch.isspace():
            before = ch
        i += 1
    return None


def _js_arrow(sm: SourceMap, match: re.Match[str]) -> Declaration | None:
    text = sm.masked
    start = match.start() + len(match.group()) - len(match.group().lstrip())
    limit = sm.header_limit(start)
    pos = sm.skip_space(match.end(), limit)
    async_match = re.match(r"async\b", text[pos:limit])
    if async_match:
        later = sm.skip_space(pos + async_match.end(), limit)
        if later < limit and (text[later] in "(<" or re.match(r"[A-Za-z_$][\w$]*\s*=>", text[later:limit])):
            pos = later
    if pos < limit and text[pos] == "<":
        close = sm.pair(pos, "<", ">", limit)
        if close is None:
            return None
        pos = sm.skip_space(close + 1, limit)
    if pos < limit and text[pos] == "(":
        close = sm.pair(pos, "(", ")", limit)
        if close is None:
            return None
        pos = sm.skip_space(close + 1, limit)
    else:
        param = re.match(r"[A-Za-z_$][\w$]*", text[pos:limit])
        if not param:
            return None
        pos = sm.skip_space(pos + param.end(), limit)
    if pos < limit and text[pos] == ":":
        # Common TS typed arrow return. Do not scan past a statement.
        arrow = text.find("=>", pos + 1, limit)
        if arrow < 0 or ";" in text[pos:arrow]:
            return None
        pos = arrow
    if not text.startswith("=>", pos):
        return None
    after = sm.skip_space(pos + 2, limit)
    end = sm.extent(after) if after < limit and text[after] == "{" else None
    header_end = after + 1 if end is not None else sm.line_end(pos)
    sig = sm.signature(start, header_end)
    return Declaration(sm.line(start), "function", sig, end)


def javascript_declarations(sm: SourceMap) -> list[Declaration]:
    text = sm.masked
    result: list[Declaration] = []
    scopes: list[tuple[int, int, str]] = []
    matches = list(_JS_DECL.finditer(text))
    for k, match in enumerate(matches):
        start = match.start() + len(match.group()) - len(match.group().lstrip())
        kind = match.group("typekind") or "function"
        limit = matches[k + 1].start() if k + 1 < len(matches) else len(text)
        opener = sm.body_open(match.end(), limit, angle=True)
        end = sm.extent(opener)
        if kind in {"class", "interface"} and opener is not None and opener in sm.pairs:
            scopes.append((opener, sm.pairs[opener], kind))
        header = opener + 1 if opener is not None else sm.line_end(start)
        # For a one-line legacy declaration, retain the first line when the
        # body cannot be recognized, otherwise show an unambiguous header.
        sig = sm.signature(start, header)
        if sig:
            result.append(Declaration(sm.line(start), kind, sig, end))

    arrow_starts: set[tuple[int, str]] = set()
    for match in _JS_VAR.finditer(text):
        arrow = _js_arrow(sm, match)
        if arrow:
            result.append(arrow)
            arrow_starts.add((arrow.start, match.group(1)))

    # Exported named values are part of a module's public surface even
    # when initialized via a factory call rather than an arrow expression.
    # Keep local arbitrary variables excluded from this declaration index.
    exports = list(_JS_EXPORTED_VAR.finditer(text))
    for k, match in enumerate(exports):
        offset = match.start() + len(match.group()) - len(match.group().lstrip())
        line = sm.line(offset)
        if (line, match.group(1)) in arrow_starts:
            continue
        limit = sm.header_limit(offset, exports[k+1].start() if k+1 < len(exports) else len(text))
        start_depth = sm.depth(offset)
        parens = brackets = 0
        terminal = None
        for j in range(match.end(), limit):
            ch = text[j]
            if ch == "(":
                parens += 1
            elif ch == ")" and parens:
                parens -= 1
            elif ch == "[":
                brackets += 1
            elif ch == "]" and brackets:
                brackets -= 1
            elif ch == ";" and not parens and not brackets and sm.depth(j) == start_depth:
                terminal = j
                break
        end = sm.line(terminal) if terminal is not None else line
        sig = sm.signature(offset, sm.line_end(offset))
        if sig:
            result.append(Declaration(line, "variable", sig, end))

    # Inspect each scope at its own lexical depth rather than rescanning all
    # nested candidates. Member names must already begin on the same line.
    by_depth: dict[int, list[int]] = {}
    if scopes:
        for candidate in sm.candidates:
            by_depth.setdefault(sm.depth(candidate), []).append(candidate)
    for opener, closer, scope_kind in scopes:
        scope_candidates = by_depth.get(sm.depth(opener + 1), [])
        begin_i = bisect.bisect_left(scope_candidates, opener + 1)
        end_i = bisect.bisect_left(scope_candidates, closer)
        consumed = opener + 1
        for candidate in scope_candidates[begin_i:end_i]:
            if candidate < consumed:
                continue
            line_limit = min(closer, sm.line_end(candidate))
            offset = sm.skip_space(candidate, line_limit)
            if offset >= line_limit:
                continue
            if offset >= closer or sm.line(candidate) != sm.line(offset):
                continue
            # A matching method can begin only at a direct class/interface
            # member boundary (not inside an object literal or method body).
            limit = sm.header_limit(offset, closer)
            match = _JS_METHOD.match(text, offset, limit)
            if not match or match.group("name") in _JS_RESERVED:
                continue
            pos = sm.skip_space(match.end(), limit)
            if pos < limit and text[pos] == "<":
                close_generic = sm.pair(pos, "<", ">", limit)
                if close_generic is None:
                    continue
                pos = sm.skip_space(close_generic + 1, limit)
            if pos >= limit or text[pos] != "(":
                continue
            close_params = sm.pair(pos, "(", ")", limit)
            if close_params is None:
                continue
            terminal = _return_terminal(sm, close_params + 1, limit)
            bodyless = scope_kind == "interface" or re.search(r"\babstract\s+", match.group()) is not None
            if terminal is None:
                if not bodyless:
                    continue
                end_offset = sm.line_end(close_params)
                end = sm.line(close_params)
            else:
                index, token = terminal
                if token == "{":
                    end = sm.extent(index)
                    if end is None or sm.pairs[index] > closer:
                        continue
                    end_offset = index + 1
                elif token == ";" or bodyless:
                    end = sm.line(index)
                    end_offset = index + 1
                else:
                    continue
            sig = sm.signature(offset, end_offset)
            if sig:
                result.append(Declaration(sm.line(offset), "method", sig, end))
                consumed = end_offset
    return sorted(set(result), key=lambda r: (r.start, r.kind, r.signature))
