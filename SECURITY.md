# Security policy

ContextCompact Core runs locally and is intended for selected UTF-8 source files. Its secret redaction is pattern-based and best-effort; it can miss secrets. Compacted output is lossy and can omit important context. Never pass credentials, private logs, real data or unreviewed output to an AI provider. Inspect output and retrieve original source lines when a task depends on details.

Report suspected security issues using GitHub private vulnerability reporting if available. Otherwise open an issue requesting a private reporting channel without including secrets, personal data or exploit details. Include version, impact and a minimal synthetic example. Do not test on systems you do not own or have permission to test.
