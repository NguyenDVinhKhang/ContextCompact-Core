# ContextCompact Core

A lightweight, local Python toolkit for converting selected source files into compact, structured context for coding assistants. Extracted from the L0 context engine of AGY Auto-Compact v2.0.0 (December 2026). This is the initial standalone public core, not the entire Antigravity integration.

## Features
- Extracts code symbols, headings and source line references from UTF-8 text.
- Compiles context into IR, TOON-style, Markdown or JSON representations.
- Vietnamese/English search hints are auxiliary; the original prompt remains distinct.
- Pattern-based secret redaction is a best-effort precaution, not a guarantee.
- No runtime third-party Python dependencies or API calls. No shell execution, account access, model routing, or conversation storage are included.

## Quick start
Python 3.12+; run from the checkout:
```sh
python -m contextcompact contextcompact/l0_context/parsers.py --query "parse source" --format ir
python -m unittest discover -s tests -v
```

Run on non-sensitive project files only. Review the output before sharing it with any AI provider. This package is independent; not affiliated with Google or Anthropic. Exact token savings depend on the tokenizer and input; this release makes no claim of measured community adoption or a universal savings rate.

## License
MIT. The license covers this extracted core only; it does not cover the parent project or unrelated dependencies.

## Reproducible benchmark
See [the local benchmark on FGrok Community](BENCHMARK.md) for the measured byte reduction, extracted symbol coverage and a working API example. These are not model-token or community-adoption metrics.

See [the live Antigravity read-only smoke test](ANTIGRAVITY_SMOKE.md) for one verified agent workflow.
