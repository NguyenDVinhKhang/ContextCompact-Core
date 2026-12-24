# Changelog

## 0.2.1 (development)

- Preserve source offsets while masking comments and common string, template and regex literals before declaration indexing.
- Improve declaration recognition and balanced spans across Python, JS/TS, Go, Rust, SQL, Java, C#, C++ and PowerShell without extra dependencies.
- Respect variable-length Markdown code fences when indexing headings and links.
- Bound sparse JS member scans to each candidate line and lexical depth; avoid quadratic declaration suffix copies.
- Add labeled multilingual parser regression fixtures and MCP output cap and query redaction tests.
- Keep indexing heuristic, not a full syntax/semantic parser; review source before acting.

## 0.2.0 (2026-12-24)

- Add optional local STDIO MCP adapter (official Python SDK), separate from the dependency-free core.
- Add `pack_context`, `inspect_file`, and `compare_context` for explicit project-relative source paths.
- Compare redacted UTF-8 representation bytes and fall back to redacted source when packing is not smaller.
- Bound file counts and bytes; check canonical names and exclude hidden/sensitive/linked paths and unsupported or binary data. Improve redaction of common single-line credential assignments and reject sensitive YAML blocks.
- Add an installable CLI entry point while preserving `python -m contextcompact`.
- Add core-adapter and optional MCP protocol regression tests and setup instructions.

## 0.1.0

- Initial standalone public core and benchmark reports.
