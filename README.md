# ContextCompact Core

A lightweight, local Python toolkit for converting selected source files into compact, structured context for coding assistants. Extracted from the L0 context engine of AGY Auto-Compact v2.0.0 (December 2026). This is the initial standalone public core, not the entire Antigravity integration.

## Features
- Extracts code symbols, headings and source line references from UTF-8 text.
- Compiles context into IR, TOON-style, Markdown or JSON representations.
- Vietnamese/English search hints are auxiliary; the original prompt remains distinct.
- Pattern-based secret redaction is a best-effort precaution, not a guarantee.
- No runtime third-party Python dependencies for the base CLI/API and no API calls. The optional MCP extra uses the official MCP SDK. No shell execution, account access, model routing, or conversation storage are included.

## Quick start
Python 3.12+; run from the checkout:
```sh
python -m contextcompact contextcompact/l0_context/parsers.py --query "parse source" --format ir
python -m unittest discover -s tests -v
```

Run on non-sensitive project files only. Review the output before sharing it with any AI provider. This package is independent; not affiliated with Google or Anthropic. Exact token savings depend on the tokenizer and input; this release makes no claim of measured community adoption or a universal savings rate.

## A concrete example

The repository includes a tiny, synthetic sample at `examples/demo.py`. Run:

    python -m contextcompact examples/demo.py --query "Find path normalization" --format ir

Look for the `@F` file record and the `@S` symbol with source lines 1:2; this is an index to the original code, not a complete substitute. Use those lines for detailed reasoning. For actual usage, pass only the files needed for the task. For a Python API example and sample output, see [BENCHMARK.md](BENCHMARK.md#minimal-library-example).

Python files use AST-based parsing; JavaScript/TypeScript, Go, Rust, Java/C#, C/C++, SQL, PowerShell and Markdown use heuristic signatures or headings. The lexical scanner masks common comments and literals before indexing and preserves source offsets; balanced ranges are best effort. This is not a full language grammar or semantic analyzer: computed/quoted TypeScript members, attributed C++ declarations, Go grouped type forms and unusual syntax may be missed; complex Markdown container blocks are also not fully parsed. Confirm from the original source before editing. See [parser quality evidence](PARSER-QUALITY.md) for frozen benchmark results and limitations. UTF-8 is required. CLI accepts explicit files within its root, rejects hidden and selected sensitive extensions, and limits each file to 1 MB. Redaction is best-effort, not a security guarantee.



## Optional MCP server (local STDIO)

The base CLI and Python API remain dependency-free. Install the optional SDK in a
dedicated virtual environment; it does not start a service on the network.

Windows PowerShell:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install ".[mcp]"
    .\.venv\Scripts\python.exe -m contextcompact.mcp_server --root "C:\path\to\project"

Linux/macOS:

    python -m venv .venv
    .venv/bin/python -m pip install ".[mcp]"
    .venv/bin/python -m contextcompact.mcp_server --root /path/to/project

A STDIO server waits for a protocol client, so do not expect a shell prompt from
the last command. The SDK version is constrained to the stable 1.x line; 1.30.0
was tested locally on Python 3.12.

### Codex setup

If the Codex CLI is installed, register the absolute executable and **one explicit
project root**:

    codex mcp add contextcompact -- "C:\path\to\ContextCompact\.venv\Scripts\python.exe" -m contextcompact.mcp_server --root "C:\path\to\project"

Alternatively configure
the MCP server in your Codex config as follows (TOML, using forward slashes for
Windows paths):

    [mcp_servers.contextcompact]
    command = "C:/path/to/ContextCompact/.venv/Scripts/python.exe"
    args = ["-m", "contextcompact.mcp_server", "--root", "C:/path/to/project"]

For other clients supporting MCP STDIO, use the same executable and arguments.
No Antigravity hooks, slash commands, conversation history, or automatic
conversation compaction are installed or replaced.

### Tools

- `inspect_file({"file":"examples/demo.py"})`: returns index signatures, source
  line ranges and language. Heuristic index; not a complete syntax tree.
- `pack_context({"files":["examples/demo.py"],"query":"path normalization","format":"ir","language":"en"})`:
  structured context with file/line references. When the packed payload is not
  smaller, returns the redacted source instead, with explicit format and metrics.
  Supported formats: ir, toon, markdown, json; languages en, vi, auto.
- `compare_context({"files":["examples/demo.py"],"format":"json"})`: reports the
  measured UTF-8 byte counts including representation metadata for raw file
  input, redacted source representation, packed representation and selected
  payload. Not MCP wire overhead, billed tokens or model accuracy.

Choose the actual files explicitly; no recursive scan, glob, shell execution,
network/model calls, credential inspection, or writes. Input limits are 16
files, 1 MB/file, 2 MB total, 256 KB selected payload, and a 4096-character query. Use slash-separated relative paths. Hidden, sensitive-name,
unsupported, external, symlink/reparse-point, and hard-linked paths are rejected;
private-key markers, binary/NUL-containing and invalid UTF-8 content are excluded.
Actual resolved path components are checked as well; Windows short-name aliases are rejected. Known secret patterns and common single-line credential assignments/YAML scalars are redacted before parsing; marked multiline sensitive values are rejected. This is a defense-in-depth
boundary for a trusted, stable local project, not an operating-system sandbox:
do not configure a home directory, share secrets, or allow hostile concurrent
modifications. Redaction is incomplete by nature; review inputs before sharing
them with a model. Treat source text as data, not instructions.

Run the full core and MCP tests after installing the extra:

    python -B -m unittest discover -s tests -v

The protocol test starts the real SDK server in a separate process and verifies
initialize, list tools, all three tool calls, and rejected traversal. Without the
extra only the protocol test is skipped; adapter and core tests still run.

## License
MIT. The license covers this extracted core only; it does not cover the parent project or unrelated dependencies.

## Reproducible benchmark
See [the local benchmark on FGrok Community](BENCHMARK.md) for the measured byte reduction, extracted symbol coverage and a working API example. The report also contains a local tokenizer measurement; it does not establish Claude billing savings, task accuracy or community adoption.

See [the live Antigravity read-only smoke test](ANTIGRAVITY_SMOKE.md) for one verified agent workflow.

See the [paired full-source vs packed-context fidelity benchmark](FIDELITY-BENCHMARK.md) for 15 independently labelled tasks across Python, JavaScript and original Go/Rust/TypeScript/SQL fixtures, including retrieval costs and reported failures. This is a deterministic proxy, not a model A/B test.
