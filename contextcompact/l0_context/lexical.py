"""Conservative lexical masking for the dependency-free declaration index.

All masks have exactly the same character offsets and newline positions as
the supplied text. This is a scanner, not a validating language grammar.
Unknown/malformed literals are masked conservatively rather than interpreted
as declarations. Imports may inspect the comment-free view only after a
visible lexical token has established that the match is real.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_JS = {"javascript", "typescript"}
_CLIKE = _JS | {"go", "rust", "java", "csharp", "c", "cpp", "sql"}
_REGEX_PREFIX = frozenset({
    "", "=", "(", "[", "{", ",", ":", ";", "!", "?", "~", "+", "-", "*",
    "%", "&", "|", "^", "<", ">", "return", "throw", "case", "yield",
    "await", "typeof", "void", "delete", "in", "of", "instanceof",
})
_WORD = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_RUST_RAW = re.compile(r"(?:br|cr|r)(#{0,255})\"")
_CPP_RAW = re.compile(r'(?:u8|u|U|L)?R"([^\s\\()]{0,16})\(')
_SQL_DOLLAR = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")
_RUST_CHAR = re.compile(r"'(?:[^'\\\r\n]|\\(?:x[0-9A-Fa-f]{2}|u\{[0-9a-fA-F_]{1,8}\}|.))'")
_PS_HERE_START = re.compile(r"[ \t]*\r?\n")


@dataclass(frozen=True)
class LexicalView:
    code: str
    no_comments: str
    literal_starts: frozenset[int]


def _blank(value: str) -> str:
    return "".join(ch if ch in "\r\n" else " " for ch in value)


def _skip_line(text: str, start: int, *, continued: bool = False) -> int:
    end = text.find("\n", start)
    while continued and end != -1 and text[start:end].rstrip("\r").endswith("\\"):
        start = end + 1
        end = text.find("\n", start)
    return len(text) if end == -1 else end


def _skip_block(text: str, start: int, opener: str, closer: str, nested: bool) -> int:
    if not nested:
        end = text.find(closer, start + len(opener))
        return len(text) if end < 0 else end + len(closer)
    level, pos = 1, start + len(opener)
    while pos < len(text):
        if text.startswith(opener, pos):
            level += 1
            pos += len(opener)
        elif text.startswith(closer, pos):
            level -= 1
            pos += len(closer)
            if level == 0:
                return pos
        else:
            pos += 1
    return len(text)


def _skip_quote(
    text: str, start: int, quote: str, *, escapes: str = "\\",
    doubled: bool = False, multiline: bool = False,
) -> int:
    pos = start + len(quote)
    while pos < len(text):
        if escapes and text[pos] in escapes:
            pos = min(pos + 2, len(text))
        elif text.startswith(quote, pos):
            if doubled and text.startswith(quote + quote, pos):
                pos += 2 * len(quote)
            else:
                return pos + len(quote)
        elif not multiline and text[pos] in "\r\n":
            # Recover at the next logical line for an invalid single-line
            # literal; never erase the rest of a file because of one typo.
            return pos
        else:
            pos += 1
    return pos


def _skip_regex(text: str, start: int) -> int | None:
    pos, in_class = start + 1, False
    while pos < len(text) and text[pos] not in "\r\n":
        ch = text[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            pos += 1
            while pos < len(text) and text[pos].isalpha():
                pos += 1
            return pos
        pos += 1
    return None


def _skip_template(text: str, start: int, depth: int = 0) -> int:
    """Mask a JS template including recursively nested interpolation/literals."""
    if depth >= 64:
        return len(text)
    pos = start + 1
    while pos < len(text):
        if text[pos] == "\\":
            pos = min(len(text), pos + 2)
        elif text[pos] == chr(96):
            return pos + 1
        elif text.startswith("$" + "{", pos):
            pos = _skip_js_expression(text, pos + 2, depth + 1)
        else:
            pos += 1
    return len(text)


def _skip_js_expression(text: str, start: int, depth: int) -> int:
    if depth >= 64:
        return len(text)
    pos, braces, previous = start, 1, ""
    while pos < len(text):
        char = text[pos]
        if char.isspace():
            pos += 1
            continue
        if text.startswith("//", pos):
            pos = _skip_line(text, pos)
            continue
        if text.startswith("/*", pos):
            pos = _skip_block(text, pos, "/*", "*/", False)
            continue
        if char in "'\"":
            pos = _skip_quote(text, pos, char)
            previous = "literal"
            continue
        if char == chr(96):
            pos = _skip_template(text, pos, depth)
            previous = "literal"
            continue
        if char == "/" and previous in _REGEX_PREFIX:
            end = _skip_regex(text, pos)
            if end is not None:
                pos, previous = end, "literal"
                continue
        if char == "{":
            braces += 1
        elif char == "}":
            braces -= 1
            if braces == 0:
                return pos + 1
        word = _WORD.match(text, pos)
        if word:
            previous, pos = word.group(), word.end()
        else:
            previous, pos = char, pos + 1
    return len(text)


def lexical_view(text: str, language: str) -> LexicalView:
    code_parts: list[str] = []
    uncommented_parts: list[str] = []
    literal_starts: set[int] = set()
    pos = copied = 0
    previous = ""

    def emit(start: int, end: int, *, comment: bool) -> None:
        nonlocal copied
        raw = text[copied:start]
        literal = text[start:end]
        code_parts.extend((raw, _blank(literal)))
        uncommented_parts.extend((raw, _blank(literal) if comment else literal))
        if not comment:
            literal_starts.add(start)
        copied = end

    while pos < len(text):
        char = text[pos]
        if char.isspace():
            pos += 1
            continue
        end = None
        comment = False
        if language in _CLIKE:
            if language != "sql" and text.startswith("//", pos):
                end, comment = _skip_line(text, pos, continued=language in {"c", "cpp"}), True
            elif text.startswith("/*", pos):
                end, comment = _skip_block(text, pos, "/*", "*/", language in {"rust", "sql"}), True
            elif language == "sql" and text.startswith("--", pos):
                end, comment = _skip_line(text, pos), True
        elif language == "powershell":
            if text.startswith("<#", pos):
                end, comment = _skip_block(text, pos, "<#", "#>", False), True
            elif char == "#":
                end, comment = _skip_line(text, pos), True

        if end is None:
            if language == "rust":
                raw = _RUST_RAW.match(text, pos)
                if raw:
                    closer = '"' + raw.group(1)
                    stop = text.find(closer, raw.end())
                    end = len(text) if stop < 0 else stop + len(closer)
                elif char == "'":
                    # Rust lifetimes are not quoted strings. Mask only a valid
                    # short character literal (including common escapes).
                    literal = _RUST_CHAR.match(text, pos)
                    if literal:
                        end = literal.end()
            elif language in {"c", "cpp"}:
                raw = _CPP_RAW.match(text, pos)
                if raw:
                    closer = ")" + raw.group(1) + '"'
                    stop = text.find(closer, raw.end())
                    end = len(text) if stop < 0 else stop + len(closer)
            elif language == "sql" and char == "$":
                raw = _SQL_DOLLAR.match(text, pos)
                if raw:
                    delimiter = raw.group()
                    stop = text.find(delimiter, raw.end())
                    end = len(text) if stop < 0 else stop + len(delimiter)
            elif language == "powershell" and text.startswith(('@\"', "@'"), pos):
                opener = text[pos:pos + 2]
                after = pos + 2
                if _PS_HERE_START.match(text, after):
                    closer = re.compile(r"(?m)^[ \t]*" + re.escape(opener[1] + "@"))
                    match = closer.search(text, after)
                    end = len(text) if match is None else match.end()
            elif language == "csharp" and text.startswith('@"', pos):
                end = _skip_quote(text, pos + 1, '"', escapes="", doubled=True, multiline=True)

        if end is None:
            if language in _JS and char == chr(96):
                end = _skip_template(text, pos)
            elif language in _JS and char == "/" and previous in _REGEX_PREFIX:
                end = _skip_regex(text, pos)
            elif language == "go" and char == chr(96):
                end = _skip_quote(text, pos, chr(96), escapes="", multiline=True)
            elif language == "sql" and char in "'\"" + chr(96):
                end = _skip_quote(text, pos, char, escapes="", doubled=True, multiline=True)
            elif language == "sql" and char == "[":
                end = _skip_quote(text, pos, "]", escapes="", doubled=True, multiline=True)
                # Bracket-delimited SQL identifier starts with [, not ].
                # _skip_quote scans from pos+1 and finds the closing ].
            elif language in {"java", "csharp"} and text.startswith('"""', pos):
                width = 3
                if language == "csharp":
                    while pos + width < len(text) and text[pos + width] == '"':
                        width += 1
                end = _skip_quote(text, pos, '"' * width, escapes="", multiline=True)
            elif char in "'\"" and not (language == "rust" and char == "'"):
                if language == "powershell":
                    end = _skip_quote(text, pos, char, escapes=chr(96) if char == '"' else "",
                                      doubled=True, multiline=True)
                else:
                    end = _skip_quote(text, pos, char)

        if end is not None and end > pos:
            emit(pos, end, comment=comment)
            pos = end
            if not comment:
                previous = "literal"
            continue
        word = _WORD.match(text, pos)
        if word:
            previous, pos = word.group(), word.end()
        else:
            previous, pos = char, pos + 1

    code_parts.append(text[copied:])
    uncommented_parts.append(text[copied:])
    return LexicalView("".join(code_parts), "".join(uncommented_parts), frozenset(literal_starts))
