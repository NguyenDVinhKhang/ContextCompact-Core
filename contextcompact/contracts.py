"""Portable span contracts extracted from AGY Auto-Compact."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

class ContractValidationError(ValueError):
    """Raised when a contract payload violates type, bounds, or schema invariants."""

VALID_OUTPUT_MODES: tuple[str, ...] = ("off", "compact", "telegraphic")

VALID_SPAN_KINDS: tuple[str, ...] = ("code", "doc", "capsule")

def _require_mapping(data: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise ContractValidationError(f"{name} must be a JSON object/dict, got {type(data).__name__}")
    return data

def _require_key(data: Mapping[str, Any], key: str, parent: str) -> Any:
    if key not in data:
        raise ContractValidationError(f"Missing required field '{parent}.{key}'")
    return data[key]

def _require_str(val: Any, field_name: str, *, allow_empty: bool = False) -> str:
    if not isinstance(val, str):
        raise ContractValidationError(f"Field '{field_name}' must be str, got {type(val).__name__}")
    if not allow_empty and not val.strip():
        raise ContractValidationError(f"Field '{field_name}' must be a non-empty string")
    if "\x00" in val:
        raise ContractValidationError(f"Field '{field_name}' must not contain null bytes")
    return val

def _require_int(val: Any, field_name: str, *, min_value: int | None = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ContractValidationError(f"Field '{field_name}' must be int, got {type(val).__name__}")
    if min_value is not None and val < min_value:
        raise ContractValidationError(
            f"Field '{field_name}' must be >= {min_value}, got {val}"
        )
    return val

def _require_number(
    val: Any,
    field_name: str,
    *,
    min_value: float | None = 0.0,
    max_value: float | None = None,
) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ContractValidationError(
            f"Field '{field_name}' must be int or float, got {type(val).__name__}"
        )
    fval = float(val)
    if fval != fval or fval in (float("inf"), float("-inf")):
        raise ContractValidationError(f"Field '{field_name}' must be a finite number")
    if min_value is not None and fval < min_value:
        raise ContractValidationError(
            f"Field '{field_name}' must be >= {min_value}, got {fval}"
        )
    if max_value is not None and fval > max_value:
        raise ContractValidationError(
            f"Field '{field_name}' must be <= {max_value}, got {fval}"
        )
    return fval

def _require_enum(val: Any, field_name: str, valid_values: tuple[str, ...]) -> str:
    sval = _require_str(val, field_name)
    if sval not in valid_values:
        raise ContractValidationError(
            f"Field '{field_name}' must be one of {valid_values}, got {sval!r}"
        )
    return sval

def _require_str_list(val: Any, field_name: str, *, allow_empty_items: bool = False) -> list[str]:
    if not isinstance(val, list):
        raise ContractValidationError(f"Field '{field_name}' must be list, got {type(val).__name__}")
    out: list[str] = []
    for idx, item in enumerate(val):
        out.append(_require_str(item, f"{field_name}[{idx}]", allow_empty=allow_empty_items))
    return out

def _validate_rel_path(val: Any, field_name: str) -> str:
    sval = _require_str(val, field_name)
    normalized = sval.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ContractValidationError(f"Field '{field_name}' must be a relative path, got {sval!r}")
    parts = [p for p in normalized.split("/") if p]
    if any(p == ".." for p in parts):
        raise ContractValidationError(f"Field '{field_name}' must not contain '..' traversal")
    return sval

@dataclass
class SpanRecord:
    relPath: str
    kind: str
    language: str
    symbolKind: str
    signature: str
    startLine: int
    endLine: int
    ids: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    snippet: str = ""
    score: float = 0.0

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        _validate_rel_path(self.relPath, "SpanRecord.relPath")
        _require_enum(self.kind, "SpanRecord.kind", VALID_SPAN_KINDS)
        _require_str(self.language, "SpanRecord.language")
        _require_str(self.symbolKind, "SpanRecord.symbolKind")
        _require_str(self.signature, "SpanRecord.signature")
        _require_int(self.startLine, "SpanRecord.startLine", min_value=1)
        _require_int(self.endLine, "SpanRecord.endLine", min_value=1)
        if self.endLine < self.startLine:
            raise ContractValidationError(
                f"SpanRecord.endLine ({self.endLine}) must be >= startLine ({self.startLine})"
            )
        _require_str_list(self.ids, "SpanRecord.ids")
        _require_str_list(self.imports, "SpanRecord.imports")
        _require_str(self.snippet, "SpanRecord.snippet", allow_empty=True)
        self.score = _require_number(self.score, "SpanRecord.score", min_value=None)

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "relPath": self.relPath,
            "kind": self.kind,
            "language": self.language,
            "symbolKind": self.symbolKind,
            "signature": self.signature,
            "startLine": self.startLine,
            "endLine": self.endLine,
            "ids": list(self.ids),
            "imports": list(self.imports),
            "snippet": self.snippet,
            "score": self.score,
        }

    @classmethod
    def from_dict(cls, data: Any) -> SpanRecord:
        m = _require_mapping(data, "SpanRecord")
        return cls(
            relPath=_require_key(m, "relPath", "SpanRecord"),
            kind=_require_key(m, "kind", "SpanRecord"),
            language=_require_key(m, "language", "SpanRecord"),
            symbolKind=_require_key(m, "symbolKind", "SpanRecord"),
            signature=_require_key(m, "signature", "SpanRecord"),
            startLine=_require_key(m, "startLine", "SpanRecord"),
            endLine=_require_key(m, "endLine", "SpanRecord"),
            ids=m.get("ids", []),
            imports=m.get("imports", []),
            snippet=m.get("snippet", ""),
            score=m.get("score", 0.0),
        )
