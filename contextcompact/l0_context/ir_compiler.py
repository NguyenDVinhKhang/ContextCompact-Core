"""Symbolic IR (`@IR_V2`), TOON, Markdown, and JSON context compiler with secret redaction."""

from __future__ import annotations

import json
from typing import Any, Sequence

from ..contracts import SpanRecord, VALID_OUTPUT_MODES
from ..security.redactor import SecretRedactor
from .bilingual import detect_prompt_language, optimize_prompt_hints

OUTPUT_MODE_RULES: dict[str, str] = {
    "off": "STANDARD",
    "compact": "NO_ECHO+BULLET<=10+KEEP_EN_TERMS",
    "telegraphic": "TELEGRAPHIC<=6+NO_ECHO",
}


def _pipe_safe(value: Any) -> str:
    s = str(value if value is not None else "")
    return " ".join(s.replace("|", "/").splitlines()).strip()


def _csv_safe(value: Any) -> str:
    s = " ".join(str(value if value is not None else "").splitlines()).strip()
    if "," in s or '"' in s:
        return '"' + s.replace('"', '""') + '"'
    return s


def _normalize_span(span: SpanRecord | dict[str, Any]) -> dict[str, Any]:
    if isinstance(span, SpanRecord):
        return span.to_dict()
    return {
        "relPath": str(span.get("relPath") or span.get("rel_path") or ""),
        "kind": str(span.get("kind") or "code"),
        "language": str(span.get("language") or "text"),
        "symbolKind": str(span.get("symbolKind") or span.get("symbol_kind") or "symbol"),
        "signature": str(span.get("signature") or ""),
        "startLine": int(span.get("startLine") or span.get("start_line") or 1),
        "endLine": int(span.get("endLine") or span.get("end_line") or 1),
        "ids": list(span.get("ids") or []),
        "snippet": str(span.get("snippet") or span.get("content_snippet") or ""),
        "score": float(span.get("score") or 0.0),
    }


def _normalize_file(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "rel_path": str(item.get("rel_path") or item.get("relPath") or ""),
        "kind": str(item.get("kind") or "code"),
        "pagerank": float(item.get("pagerank") or item.get("pr") or 0.0),
    }


def compile_context_output(
    *,
    query: str = "",
    user_prompt: str = "",
    mode: str = "ir",
    files: Sequence[dict[str, Any]] | None = None,
    spans: Sequence[SpanRecord | dict[str, Any]] | None = None,
    capsules: Sequence[dict[str, Any]] | None = None,
    logs: Sequence[dict[str, Any]] | None = None,
    output_lang: str = "vi",
    output_mode: str = "compact",
    translate_vi: bool = True,
    advisory_route: dict[str, Any] | None = None,
    redactor: SecretRedactor | None = None,
) -> str:
    """Compile L0/L0.5 context into `ir` (`@IR_V2`), `toon`, `markdown`, or `json`."""
    fmt = (mode or "ir").strip().lower()
    if fmt not in ("ir", "toon", "markdown", "json"):
        raise ValueError(f"Unsupported output format: {mode!r}")

    out_mode = (output_mode or "compact").strip().lower()
    if out_mode not in VALID_OUTPUT_MODES:
        out_mode = "compact"

    lang = (output_lang or "vi").strip().lower()
    if lang == "auto":
        lang = detect_prompt_language(user_prompt or query)

    sec = redactor or SecretRedactor()
    norm_files = [_normalize_file(f) for f in (files or [])]
    norm_spans = [_normalize_span(s) for s in (spans or [])]
    norm_capsules = list(capsules or [])
    norm_logs = list(logs or [])

    # Ensure every file referenced by a span has an index
    file_index: dict[str, int] = {}
    for idx, f in enumerate(norm_files):
        file_index[f["rel_path"]] = idx
    for s in norm_spans:
        rp = s["relPath"]
        if rp and rp not in file_index:
            file_index[rp] = len(norm_files)
            norm_files.append({"rel_path": rp, "kind": s["kind"], "pagerank": 0.0})

    search_hint = optimize_prompt_hints(query or user_prompt, translate_vi=translate_vi)

    if fmt == "ir":
        lines: list[str] = [
            f"@IR_V2|q={_pipe_safe(query)}|lang={lang}|out={out_mode}",
            f"@O|LANG:{lang}|MODE:{out_mode}|{OUTPUT_MODE_RULES[out_mode]}",
        ]
        if search_hint:
            lines.append(f"@P|{_pipe_safe(search_hint)}")
        if user_prompt:
            # Preserve 100% verbatim original user prompt (including negations) as JSON string
            lines.append(f"@U|{json.dumps(user_prompt, ensure_ascii=False)}")
        if advisory_route is not None:
            lines.append(
                f"@M|{json.dumps(advisory_route, ensure_ascii=False, separators=(',', ':'))}"
            )
        for idx, f in enumerate(norm_files):
            lines.append(
                f"@F|{idx}|{_pipe_safe(f['rel_path'])}|{_pipe_safe(f['kind'])}|{f['pagerank']:.3f}"
            )
        for s in norm_spans:
            f_idx = file_index.get(s["relPath"], -1)
            ids_str = ",".join(str(x) for x in s["ids"][:8])
            snip = _pipe_safe(s["snippet"])[:140]
            lines.append(
                f"@S|{f_idx}|{s['startLine']}:{s['endLine']}|{_pipe_safe(s['signature'])}|{_pipe_safe(ids_str)}|{snip}"
            )
        for c in norm_capsules:
            gen = c.get("generation", 1)
            conv = _pipe_safe(c.get("conversationId") or c.get("conversation_id") or "")
            summary = _pipe_safe(c.get("summary") or c.get("nextObjective") or c.get("next_objective") or "")[:160]
            lines.append(f"@C|{gen}|{conv}|{summary}")
        for lg in norm_logs:
            log_id = _pipe_safe(lg.get("log_id") or lg.get("logId") or "")
            exit_code = lg.get("exit_code", lg.get("exitCode", 0))
            summary = _pipe_safe(lg.get("summary_text") or lg.get("summary") or "")[:160]
            lines.append(f"@L|{log_id}|{exit_code}|{summary}")
        raw_out = "\n".join(lines)

    elif fmt == "toon":
        lines = [
            f"toon_v1 q={_csv_safe(query)} lang={lang} out={out_mode}",
        ]
        if user_prompt:
            lines.append(f"user: {json.dumps(user_prompt, ensure_ascii=False)}")
        if advisory_route is not None:
            lines.append(
                f"route: {json.dumps(advisory_route, ensure_ascii=False, separators=(',', ':'))}"
            )
        lines.append(f"files[{len(norm_files)}]{{id,path,kind,pr}}:")
        for idx, f in enumerate(norm_files):
            lines.append(
                f"  {idx},{_csv_safe(f['rel_path'])},{_csv_safe(f['kind'])},{f['pagerank']:.3f}"
            )
        lines.append(f"spans[{len(norm_spans)}]{{fid,lines,sig,ids}}:")
        for s in norm_spans:
            f_idx = file_index.get(s["relPath"], -1)
            ids_str = ";".join(str(x) for x in s["ids"][:8])
            lines.append(
                f"  {f_idx},{s['startLine']}:{s['endLine']},{_csv_safe(s['signature'])},{_csv_safe(ids_str)}"
            )
        if norm_capsules:
            lines.append(f"capsules[{len(norm_capsules)}]{{gen,conv,summary}}:")
            for c in norm_capsules:
                gen = c.get("generation", 1)
                conv = _csv_safe(c.get("conversationId") or c.get("conversation_id") or "")
                summary = _csv_safe(c.get("summary") or c.get("nextObjective") or c.get("next_objective") or "")
                lines.append(f"  {gen},{conv},{summary}")
        if norm_logs:
            lines.append(f"logs[{len(norm_logs)}]{{id,exit,cmd}}:")
            for lg in norm_logs:
                log_id = _csv_safe(lg.get("log_id") or lg.get("logId") or "")
                exit_code = lg.get("exit_code", lg.get("exitCode", 0))
                cmd = _csv_safe(lg.get("command") or lg.get("summary_text") or lg.get("summary") or "")
                lines.append(f"  {log_id},{exit_code},{cmd}")
        raw_out = "\n".join(lines)

    elif fmt == "markdown":
        lines = [
            f"# Context Bundle (`{lang}` · `{out_mode}`)",
            f"- **Query:** `{query}`",
        ]
        if search_hint:
            lines.append(f"- **Search Hint:** `{search_hint}`")
        if user_prompt:
            lines.append(f"- **Original User Request:** {user_prompt}")
        if advisory_route is not None:
            lines.append(
                f"- **Advisory Route:** `{json.dumps(advisory_route, ensure_ascii=False)}`"
            )
        lines.append("")
        lines.append("## Files")
        if not norm_files:
            lines.append("- _(none)_")
        else:
            for idx, f in enumerate(norm_files):
                lines.append(
                    f"- **[{idx}] `{f['rel_path']}`** — kind: `{f['kind']}`, pagerank: `{f['pagerank']:.3f}`"
                )
        lines.append("")
        lines.append("## Spans")
        if not norm_spans:
            lines.append("- _(none)_")
        else:
            for s in norm_spans:
                ids_str = ", ".join(s["ids"][:8]) if s["ids"] else "none"
                lines.append(
                    f"- **`{s['relPath']}`** (lines `{s['startLine']}-{s['endLine']}`): "
                    f"`{s['signature']}` | identifiers: `{ids_str}`"
                )
                if s["snippet"]:
                    lines.append(f"  > {s['snippet']}")
        if norm_capsules:
            lines.append("")
            lines.append("## Capsules")
            for c in norm_capsules:
                gen = c.get("generation", 1)
                conv = c.get("conversationId") or c.get("conversation_id") or ""
                summary = c.get("summary") or c.get("nextObjective") or c.get("next_objective") or ""
                lines.append(f"- **Gen {gen}** (`{conv}`): {summary}")
        if norm_logs:
            lines.append("")
            lines.append("## Logs")
            for lg in norm_logs:
                log_id = lg.get("log_id") or lg.get("logId") or ""
                exit_code = lg.get("exit_code", lg.get("exitCode", 0))
                summary = lg.get("summary_text") or lg.get("summary") or ""
                lines.append(f"- **`{log_id}`** (exit `{exit_code}`): {summary}")
        raw_out = "\n".join(lines)

    else:  # json
        payload: dict[str, Any] = {
            "format": "json",
            "query": query,
            "searchHint": search_hint,
            "userPrompt": user_prompt,
            "outputLang": lang,
            "outputMode": out_mode,
            "advisoryRoute": advisory_route,
            "files": norm_files,
            "spans": norm_spans,
            "capsules": norm_capsules,
            "logs": norm_logs,
        }
        raw_out = json.dumps(payload, ensure_ascii=False, indent=2)

    redacted, _ = sec.redact_text(raw_out)
    return redacted
