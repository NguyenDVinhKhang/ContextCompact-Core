# Contributing

1. Python 3.12 or later; use a fresh checkout and synthetic inputs.
2. Run `python -m unittest discover -s tests -v`. For benchmarks, record the source commit, corpus manifest, tokenizer and exact command.
3. Keep changes small; add tests for supported languages, file/line references, formatting or redaction as appropriate. Show expected vs actual output.
4. Do not include private source, credentials, AI chat histories or model responses containing user data. See SECURITY.md.

Report a real task and whether original source retrieval was needed; token reduction alone does not establish preserved task accuracy.
