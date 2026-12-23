"""Static 0ms VI<->EN bilingual dictionary, FTS5 query expansion, and search hint optimizer.

Bilingual hints (`@P`) and FTS5 expansions are strictly auxiliary search aids;
they MUST NEVER replace or mutate the user's original prompt (`@U`).
"""

from __future__ import annotations

import re

VI_TO_EN_PHRASES: tuple[tuple[str, str], ...] = (
    ("cơ sở dữ liệu", "db"),
    ("co so du lieu", "db"),
    ("kiến trúc", "arch"),
    ("kien truc", "arch"),
    ("tài liệu", "doc"),
    ("tai lieu", "doc"),
    ("hiệu năng", "perf"),
    ("hieu nang", "perf"),
    ("nhận diện", "detect"),
    ("nhan dien", "detect"),
    ("huấn luyện", "train"),
    ("huan luyen", "train"),
    ("đánh giá", "eval"),
    ("danh gia", "eval"),
    ("kiểm thử", "test"),
    ("kiem thu", "test"),
    ("kiểm tra", "check"),
    ("kiem tra", "check"),
    ("mô hình", "model"),
    ("mo hinh", "model"),
    ("cấu hình", "config"),
    ("cau hinh", "config"),
    ("triển khai", "deploy"),
    ("trien khai", "deploy"),
    ("tích hợp", "integrate"),
    ("tich hop", "integrate"),
    ("xác thực", "auth"),
    ("xac thuc", "auth"),
    ("bộ nhớ đệm", "cache"),
    ("bo nho dem", "cache"),
    ("đầu vào", "input"),
    ("dau vao", "input"),
    ("đầu ra", "output"),
    ("dau ra", "output"),
    ("ngôn ngữ", "lang"),
    ("ngon ngu", "lang"),
    ("ngữ cảnh", "context"),
    ("ngu canh", "context"),
    ("bảo mật", "security"),
    ("bao mat", "security"),
    ("định tuyến", "route"),
    ("dinh tuyen", "route"),
    ("tối ưu", "optimize"),
    ("toi uu", "optimize"),
    ("nhật ký", "log"),
    ("nhat ky", "log"),
    ("chỉ mục", "index"),
    ("chi muc", "index"),
)

VI_TO_EN_WORDS: dict[str, str] = {
    "lỗi": "bug",
    "loi": "bug",
    "hàm": "fn",
    "ham": "fn",
    "lớp": "class",
    "lop": "class",
    "bảng": "table",
    "bang": "table",
    "cột": "col",
    "cot": "col",
    "dòng": "line",
    "dong": "line",
    "đếm": "count",
    "dem": "count",
    "ảnh": "image",
    "anh": "image",
    "mạng": "net",
    "mang": "net",
    "nhanh": "fast",
    "chậm": "slow",
    "cham": "slow",
    "nén": "compact",
    "nen": "compact",
    "khóa": "lock",
    "khoa": "lock",
    "tệp": "file",
    "tep": "file",
}

BILINGUAL_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"db", "database", "sqlite", "cơ sở dữ liệu", "co so du lieu"}),
    frozenset({"arch", "architecture", "kiến trúc", "kien truc"}),
    frozenset({"doc", "docs", "document", "documentation", "tài liệu", "tai lieu"}),
    frozenset({"perf", "performance", "hiệu năng", "hieu nang"}),
    frozenset({"detect", "detection", "detector", "nhận diện", "nhan dien"}),
    frozenset({"train", "training", "huấn luyện", "huan luyen"}),
    frozenset({"eval", "evaluate", "evaluation", "đánh giá", "danh gia"}),
    frozenset({"test", "testing", "unittest", "pytest", "kiểm thử", "kiem thu"}),
    frozenset({"check", "verify", "validation", "kiểm tra", "kiem tra"}),
    frozenset({"model", "llm", "mô hình", "mo hinh"}),
    frozenset({"config", "configuration", "settings", "cấu hình", "cau hinh"}),
    frozenset({"deploy", "deployment", "release", "triển khai", "trien khai"}),
    frozenset({"integrate", "integration", "tích hợp", "tich hop"}),
    frozenset({"auth", "authentication", "authorization", "xác thực", "xac thuc"}),
    frozenset({"cache", "caching", "bộ nhớ đệm", "bo nho dem"}),
    frozenset({"context", "ctx", "ngữ cảnh", "ngu canh"}),
    frozenset({"security", "redactor", "secret", "bảo mật", "bao mat"}),
    frozenset({"route", "router", "routing", "relay", "định tuyến", "dinh tuyen"}),
    frozenset({"log", "logs", "logging", "nhật ký", "nhat ky"}),
    frozenset({"index", "indexer", "fts5", "chỉ mục", "chi muc"}),
    frozenset({"bug", "error", "fix", "lỗi", "loi"}),
    frozenset({"compact", "compress", "nén", "nen"}),
)

_VI_DIACRITIC_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_FILLER_WORDS: frozenset[str] = frozenset(
    {
        "hãy",
        "hay",
        "giúp",
        "giup",
        "tôi",
        "toi",
        "mình",
        "minh",
        "với",
        "voi",
        "nhé",
        "nhe",
        "cho",
        "của",
        "cua",
        "các",
        "cac",
        "một",
        "mot",
        "please",
        "help",
        "me",
        "the",
        "a",
        "an",
    }
)


def detect_prompt_language(text: str) -> str:
    """Detect whether text is primarily Vietnamese (`vi`) or English (`en`)."""
    if not text or not text.strip():
        return "en"
    if _VI_DIACRITIC_RE.search(text):
        return "vi"
    lowered = text.lower()
    for phrase, _ in VI_TO_EN_PHRASES:
        if phrase in lowered:
            return "vi"
    return "en"


def expand_query_term_synonyms(term: str) -> list[str]:
    """Return deduplicated bilingual synonyms for a single query term or phrase."""
    cleaned = (term or "").strip().lower()
    if not cleaned:
        return []
    out: list[str] = [cleaned]
    seen: set[str] = {cleaned}

    for group in BILINGUAL_SYNONYM_GROUPS:
        if cleaned in group:
            for item in sorted(group):
                if item not in seen:
                    seen.add(item)
                    out.append(item)

    if cleaned in VI_TO_EN_WORDS:
        mapped = VI_TO_EN_WORDS[cleaned]
        if mapped not in seen:
            seen.add(mapped)
            out.append(mapped)

    for phrase, en_target in VI_TO_EN_PHRASES:
        if cleaned == phrase and en_target not in seen:
            seen.add(en_target)
            out.append(en_target)

    return out


def _sanitize_fts_token(token: str) -> str:
    cleaned = token.replace('"', "").strip()
    if not cleaned:
        return ""
    if " " in cleaned:
        return f'"{cleaned}"'
    return cleaned


def expand_fts_query(
    query: str,
    *,
    translate_vi: bool = True,
    max_terms: int = 24,
) -> str:
    """Build an FTS5-safe OR-expanded bilingual query from raw user search text."""
    raw = (query or "").strip()
    if not raw:
        return ""

    lowered = raw.lower()
    collected: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        tok = _sanitize_fts_token(term)
        if not tok or tok in seen:
            return
        if len(collected) < max(1, max_terms):
            seen.add(tok)
            collected.append(tok)

    if translate_vi:
        for phrase, en_target in VI_TO_EN_PHRASES:
            if phrase in lowered:
                _add(en_target)
                for syn in expand_query_term_synonyms(en_target):
                    _add(syn)

    for word in _WORD_RE.findall(lowered):
        if len(word) < 2 and not word.isdigit():
            continue
        _add(word)
        if translate_vi:
            for syn in expand_query_term_synonyms(word):
                _add(syn)

    return " OR ".join(collected)


def optimize_prompt_hints(
    user_prompt: str,
    *,
    translate_vi: bool = True,
    max_chars: int = 180,
) -> str:
    """Produce a compact search-hint string (`@P`) without altering the original prompt (`@U`)."""
    raw = " ".join((user_prompt or "").split())
    if not raw:
        return ""

    working = raw.lower()
    if translate_vi:
        for phrase, en_target in VI_TO_EN_PHRASES:
            if phrase in working:
                working = working.replace(phrase, f" {en_target} ")

    tokens: list[str] = []
    seen: set[str] = set()
    for word in _WORD_RE.findall(working):
        if word in _FILLER_WORDS:
            continue
        mapped = VI_TO_EN_WORDS.get(word, word) if translate_vi else word
        if mapped not in seen:
            seen.add(mapped)
            tokens.append(mapped)

    hint = " ".join(tokens)
    if len(hint) > max_chars:
        hint = hint[: max(0, max_chars - 3)].rstrip() + "..."
    return hint
