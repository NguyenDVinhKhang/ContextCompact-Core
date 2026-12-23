"""Recursive zero-leak secret redactor for transcripts, capsules, and RPC prompts."""

from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass
from typing import Any, Iterable, Iterator

REDACTED_PLACEHOLDER = "[REDACTED_SECRET]"


@functools.cache
def _get_redactor_regexes() -> dict[str, re.Pattern[str]]:
    """Compile heavy secret-detection regular expressions lazily once per process."""
    return {
        "pem": re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "basic_auth": re.compile(r"(https?://)([^/\s:@\"']+):([^/\s@\"']+)@"),
        "bearer": re.compile(
            r"(?i)\b(Bearer)\s+(?!\[REDACTED_SECRET\])([A-Za-z0-9._~+/=-]{12,})"
        ),
        "google": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
        "openai": re.compile(r"\bsk-(?:proj-|ant-[A-Za-z0-9_-]+-)?[A-Za-z0-9_-]{20,}\b"),
        "github": re.compile(
            r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{22,})\b"
        ),
        "slack": re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
        "aws": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        "env_assign": re.compile(
            r"(?m)(\b(?:[A-Za-z][A-Za-z0-9_]*_)?(?:API_KEY|SECRET|SECRET_KEY|PASSWORD|PASSWD|"
            r"CLIENT_SECRET|PRIVATE_KEY|ACCESS_TOKEN|AUTH_TOKEN|REFRESH_TOKEN|CSRF_TOKEN)"
            r"|\b[A-Za-z][A-Za-z0-9_]*_TOKEN\b)"
            r"(\s*=\s*)"
            r"(\"[^\r\n\"]+\"|'[^\r\n']+'|[^\s#;,\r\n\"']+)"
        ),
        "sensitive_key": re.compile(
            r"(?i)^(?:.*_)?(?:api_?key|secret|secret_?key|password|passwd|client_?secret|"
            r"private_?key|access_?token|auth_?token|refresh_?token|csrf_?token|authorization)$"
            r"|^[a-z0-9_]+_token$"
        ),
        "safe_token_count": re.compile(r"(?i)(?:tokens$|token_?count$|max_?token$)"),
        "json_kv": re.compile(
            r"""(?i)(["'])((?:[A-Za-z0-9_.-]*_)?(?:api_?key|secret_?key|secret|password|passwd|"""
            r"""client_?secret|private_?key|access_?token|auth_?token|refresh_?token|"""
            r"""csrf_?token|authorization)|[A-Za-z0-9_.-]+_token)\1(\s*:\s*)"""
            r"""(?:"((?:[^"\\\r\n]|\\.)*)"|'((?:[^'\\\r\n]|\\.)*)')"""
        ),
    }


@dataclass
class RedactionResult:
    """Holds sanitized payload and total number of secrets replaced."""

    value: Any
    redacted_count: int

    @property
    def data(self) -> Any:
        return self.value

    def __iter__(self) -> Iterator[Any]:
        yield self.value
        yield self.redacted_count


class SecretRedactor:
    """Recursively scrubs API keys, tokens, credentials, and runtime CSRF secrets."""

    def __init__(
        self,
        *,
        extra_secrets: Iterable[str] | None = None,
        csrf_env_var: str = "ANTIGRAVITY_CSRF_TOKEN",
    ) -> None:
        self._csrf_env_var = csrf_env_var
        self._extra_secrets: tuple[str, ...] = tuple(
            s for s in (extra_secrets or ()) if isinstance(s, str) and len(s.strip()) >= 8
        )

    def _active_literal_secrets(self) -> list[str]:
        literals: list[str] = list(self._extra_secrets)
        env_csrf = os.environ.get(self._csrf_env_var, "")
        if isinstance(env_csrf, str) and len(env_csrf.strip()) >= 8:
            literals.append(env_csrf.strip())
            if env_csrf != env_csrf.strip():
                literals.append(env_csrf)
        # Deduplicate longest-first to avoid partial replacement artifacts.
        unique = sorted(set(literals), key=len, reverse=True)
        return [s for s in unique if s != REDACTED_PLACEHOLDER]

    def redact_text(self, text: str) -> tuple[str, int]:
        """Redact sensitive substrings from `text` and return `(sanitized_text, count)`."""
        if not isinstance(text, str) or not text:
            return text, 0

        count = 0
        current = text

        rx = _get_redactor_regexes()

        # 1. Exact literal secrets (e.g. ANTIGRAVITY_CSRF_TOKEN from os.environ).
        for secret in self._active_literal_secrets():
            occurrences = current.count(secret)
            if occurrences > 0:
                current = current.replace(secret, REDACTED_PLACEHOLDER)
                count += occurrences

        # 2. PEM private key blocks.
        current, n = rx["pem"].subn(REDACTED_PLACEHOLDER, current)
        count += n

        # 3. Basic Auth URLs (https://user:pass@host -> https://[REDACTED_SECRET]@host).
        def _sub_basic_auth(match: re.Match[str]) -> str:
            nonlocal count
            user_part = match.group(2)
            pass_part = match.group(3)
            if REDACTED_PLACEHOLDER in user_part or REDACTED_PLACEHOLDER in pass_part:
                return match.group(0)
            count += 1
            return f"{match.group(1)}{REDACTED_PLACEHOLDER}@"

        current = rx["basic_auth"].sub(_sub_basic_auth, current)

        # 4. Authorization Bearer tokens.
        current, n = rx["bearer"].subn(rf"\1 {REDACTED_PLACEHOLDER}", current)
        count += n

        # 5. Provider token signatures (Google AIza, OpenAI/Anthropic sk-, GitHub, Slack, AWS).
        for key_id in ("google", "openai", "github", "slack", "aws"):
            current, n = rx[key_id].subn(REDACTED_PLACEHOLDER, current)
            count += n

        # 6. Sensitive .env-style KEY=VALUE pairs.
        def _sub_env_pair(match: re.Match[str]) -> str:
            nonlocal count
            key_name, sep, raw_val = match.group(1), match.group(2), match.group(3)
            unquoted = raw_val.strip("\"'").strip()
            if not unquoted or REDACTED_PLACEHOLDER in unquoted:
                return match.group(0)
            if unquoted.lower() in ("none", "null", "false", "true"):
                return match.group(0)
            count += 1
            return f"{key_name}{sep}{REDACTED_PLACEHOLDER}"

        current = rx["env_assign"].sub(_sub_env_pair, current)

        # 7. Serialized JSON / dict key-value credential pairs ("key": "value" / 'key': 'value').
        def _sub_json_kv(match: re.Match[str]) -> str:
            nonlocal count
            key_quote, key_name, sep = match.group(1), match.group(2), match.group(3)
            if rx["safe_token_count"].search(key_name):
                return match.group(0)
            dq_val, sq_val = match.group(4), match.group(5)
            raw_val = dq_val if dq_val is not None else (sq_val or "")
            unquoted = raw_val.strip()
            if not unquoted or REDACTED_PLACEHOLDER in unquoted:
                return match.group(0)
            if unquoted.lower() in ("none", "null", "false", "true"):
                return match.group(0)
            val_quote = '"' if dq_val is not None else "'"
            count += 1
            return f"{key_quote}{key_name}{key_quote}{sep}{val_quote}{REDACTED_PLACEHOLDER}{val_quote}"

        current = rx["json_kv"].sub(_sub_json_kv, current)
        return current, count

    def redact(self, payload: Any) -> RedactionResult:
        """Recursively redact secrets across `str`, `dict`, `list`, and `tuple` structures."""
        sanitized, count = self._redact_recursive(payload)
        return RedactionResult(value=sanitized, redacted_count=count)

    def _is_sensitive_dict_key(self, key: str) -> bool:
        rx = _get_redactor_regexes()
        if rx["safe_token_count"].search(key):
            return False
        return bool(rx["sensitive_key"].match(key))

    def _redact_recursive(self, obj: Any) -> tuple[Any, int]:
        if isinstance(obj, str):
            return self.redact_text(obj)

        if isinstance(obj, dict):
            out_dict: dict[Any, Any] = {}
            total = 0
            for k, v in obj.items():
                if isinstance(k, str):
                    clean_k, k_cnt = self.redact_text(k)
                    total += k_cnt
                else:
                    clean_k = k

                if (
                    isinstance(k, str)
                    and self._is_sensitive_dict_key(k)
                    and isinstance(v, str)
                    and v.strip()
                    and v != REDACTED_PLACEHOLDER
                ):
                    out_dict[clean_k] = REDACTED_PLACEHOLDER
                    total += 1
                else:
                    clean_v, v_cnt = self._redact_recursive(v)
                    out_dict[clean_k] = clean_v
                    total += v_cnt
            return out_dict, total

        if isinstance(obj, list):
            out_list: list[Any] = []
            total = 0
            for item in obj:
                clean_item, item_cnt = self._redact_recursive(item)
                out_list.append(clean_item)
                total += item_cnt
            return out_list, total

        if isinstance(obj, tuple):
            out_items: list[Any] = []
            total = 0
            for item in obj:
                clean_item, item_cnt = self._redact_recursive(item)
                out_items.append(clean_item)
                total += item_cnt
            return tuple(out_items), total

        return obj, 0
