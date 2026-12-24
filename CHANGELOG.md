# Changelog

## 0.2.0 (development branch)

- Add optional local STDIO MCP adapter (official Python SDK), separate from the dependency-free core.
- Add `pack_context`, `inspect_file`, and `compare_context` for explicit project-relative source paths.
- Compare redacted UTF-8 representation bytes and fall back to redacted source when packing is not smaller.
- Bound file counts and bytes; check canonical names and exclude hidden/sensitive/linked paths and unsupported or binary data. Improve redaction of common single-line credential assignments and reject sensitive YAML blocks.
- Add an installable CLI entry point while preserving `python -m contextcompact`.
- Add core-adapter and optional MCP protocol regression tests and setup instructions.

## 0.1.0

- Initial standalone public core and benchmark reports.
