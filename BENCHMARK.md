# FGrok Community context-packing benchmark

This independent, local benchmark uses the actual public source of [fgrok-community](https://github.com/NguyenDVinhKhang/fgrok-community) (formerly xgrok-community), not synthetic repeated strings. The input is every JavaScript file under its src/ directory. It does not execute XGrok, start a server, access a network, or send source to an AI provider.

## Reproduce

From a ContextCompact Core checkout, with a local checkout of FGrok Community next to it (or choose a different input path):

    python -B -m benchmarks.benchmark_xgrok --root ../fgrok-community

The old local checkout folder name also works; pass its actual path. Python 3.12+; no additional dependencies. Source sizes use UTF-8 text with normalized LF newlines, concatenated without filenames, separators, or prompt overhead. Output sizes include ContextCompact's own representation and query overhead. Process timing varies by machine. The script accepts the XGrok checkout path, and prints aggregate measurements rather than source snippets.

## Observed result

ContextCompact Core v0.1.0; FGrok Community v3.1.1 (published under the former XGrok name at commit b98074838e6b9a79393c792ff8aff9b1841cee29).

22 JavaScript files; 10,173 lines; 210 extracted symbol spans, across all 22 files. The source manifest SHA-256 (sorted relative paths and SHA-256 of each on-disk file, joined by LF) is:

    03e81765042562d8d46892ad939cb8a99d7e1ca0586bd0c60d1e23b3115abbe0

| Format | Characters | UTF-8 bytes | Byte reduction vs source |
|---|---:|---:|---:|
| Full source baseline | 359,726 | 359,748 | — |
| IR | 41,229 | 41,233 | 88.54% |
| TOON | 12,550 | 12,550 | 96.51% |
| Markdown | 67,824 | 67,879 | 81.13% |
| JSON | 113,621 | 113,631 | 68.41% |

IR and JSON both represent all 22 file records and all 210 extracted span records; each source line range is within its source file. IR includes the key symbols XgrokAgent, XgrokEdgeServer, XMuxSession, TrafficPolicyEngine and LocalInspectorServer.

## Limits

The compact formats are **lossy symbol summaries**, not equivalent substitutes for full source. Coverage means extracted file and span records were retained; it is not proof every code construct was parsed or that a coding assistant can correctly solve a task from the summary alone. A user or agent should retrieve the original lines when needed.

These are **byte/character reductions, not measured token savings, API charges, model accuracy, or externally verified adoption**. The original byte-only run did not use a tokenizer; see the separate local measurement below. Savings depend on format, source, tokenizer and task.

## Minimal library example

The toolkit can be imported without an Antigravity session. Given a Python function,
extract its symbol and render a compact IR file/line reference:

    from contextcompact import parse_file_content, compile_context_output
    source = "def normalize_path(value):\n    return value.strip().lower()\n"
    spans = parse_file_content("example.py", source).spans
    print(compile_context_output(
        query="Find path normalization", mode="ir", spans=spans,
        files=[{"rel_path": "example.py", "kind": "code"}], output_lang="en"
    ))

Verified output (selected rows):

    @F|0|example.py|code|0.000
    @S|0|1:2|def normalize_path(value)||def normalize_path(value):     return value.strip().lower()

The file ID and line range can guide an assistant to the original code when the
summary is insufficient. A tiny example can be larger than its original input;
the measured reduction comes from a larger real source corpus.

Python symbols are parsed using AST. The parser also has signature/heading/link
heuristics for JavaScript/TypeScript, Go, Rust, Java/C#, C/C++, SQL, PowerShell
and Markdown, plus extension recognition for JSON, TOML and YAML. The benchmark
measures JavaScript source only; it is not an accuracy benchmark for all languages.

## Optional local token count

On the same 22 public JavaScript source files, an additional run using tiktoken 0.13.0 and OpenAI's o200k_base encoding measured:

| Format | Tokens | Reduction vs raw source |
|---|---:|---:|
| Full source | 93,241 | 0% |
| IR | 12,539 | 86.55% |
| TOON | 4,426 | 95.25% |
| Markdown | 20,202 | 78.33% |
| JSON | 33,472 | 64.10% |

Reproduce with the optional tiktoken library installed:

    python -B -m benchmarks.benchmark_xgrok --root ../fgrok-community --tokenizer o200k_base

The first tokenizer use may download its public vocabulary; tokenization itself runs locally. Source code is not sent to any model API. The encoding is **not Anthropic's tokenizer**; these results do not measure Claude billing, accuracy, or net savings after retrieving omitted source lines. The payload is a lossy representation, not a lossless replacement.
