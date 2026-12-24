# Antigravity integration smoke test (2026-12-23)

One live, read-only trial in the Antigravity desktop app (AGY Lab), using its
existing Gemini Helium High model on Starter Quota. This records a concrete
agent workflow, not a claimed production integration, third-party adoption,
or a controlled token/quality A/B experiment.

## Input and method

1. Prepare a new local workspace containing only the public FGrok Community
   v3.1.1 source files under src/ (22 JavaScript files), and compile them to IR
   with ContextCompact Core v0.1.0. The normalized full source is 359,748
   UTF-8 bytes; the IR is 41,233 bytes.
2. Open that workspace as a new local Antigravity project and start one new
   conversation. Ask the agent to read context.ir.txt first, identify the
   class spans for XgrokEdgeServer, XgrokAgent and LocalInspectorServer, then
   read src/server/edge.js lines 97–115 for the two listener defaults and two
   non-loopback guards. Require read-only file access, without commands,
   other-workspace access, edits or configuration changes.
3. The Antigravity UI showed "Reading context.ir.txt" and subsequently
   "Reading edge.js"; the completed response reported two reads, the IR
   (lines 1–235) followed by the targeted original edge.js lines 97–115.
   No additional tool actions were observed. No screenshot with account or
   unrelated workspace details is included.

## Observed result (independent check against the public source)

| Expected evidence | Agent result | Status |
|---|---|---|
| Edge class in src/server/edge.js | 97–109, and noted secondary IR span 110–386 | Match |
| Agent class in src/agent/agent.js | 370–901 | Match |
| Inspector class in src/agent/inspector.js | 66–298 | Match |
| Default edge listener host (edge.js:101) | 127.0.0.1 | Match |
| Default admin listener host (edge.js:105) | 127.0.0.1 | Match |
| Loopback check (edge.js:110) | 127.0.0.1, localhost, ::1, [::1] | Match |
| Non-loopback edge guard (edge.js:111) | Tunnel authentication required | Match |
| Non-loopback admin guard (edge.js:112) | Admin token required when enabled | Match |

The four IR records were matched against generated IR lines 37, 44, 217 and
218. All 22 copied source files had the same source-manifest SHA-256 before
and after the trial:

    03e81765042562d8d46892ad939cb8a99d7e1ca0586bd0c60d1e23b3115abbe0

Result: three of three requested symbol/path/span matches and five of five
security facts matched the checked source.

## Limitations

The result establishes one working packed-context-to-original-source
retrieval workflow on public code in a real AI coding assistant. The prompt
is intentionally narrow; the source range to verify was supplied rather
than inferred autonomously. It does not establish automatic installation,
end-to-end token savings, billing reductions, general semantic correctness,
latency gains, or external community uptake. The reported 88.54% IR byte
reduction is a local packaging benchmark, not the total tokens consumed by
the Antigravity session. No model/token telemetry was accessed.

## Optional MCP integration smoke test (2026-12-24)

A later read-only trial used the stable official MCP Python SDK 1.30.0 on
Python 3.12, with the three local STDIO tools registered temporarily in
Antigravity/AGY Lab on Windows. The existing public-only FGrok fixture project
was selected as the MCP root.

The live agent execution trace showed `list_resources` (zero results) and three
MCP tool calls against the explicit relative path `src/server/edge.js`:
`inspect_file`, `pack_context`, and `compare_context`. The model was Gemini
Helium High; the agent completed in 23 seconds. The response reported 15
symbol ranges including XgrokEdgeServer lines 97:109, in agreement with the
previous trial. `pack_context` and `compare_context` reported identical sizes:

| Measurement | UTF-8 bytes |
|---|---:|
| Original file | 52,748 |
| Redacted source representation (JSON with boundaries) | 55,792 |
| Packed IR / selected payload | 3,196 |

The selected IR payload was 94.27% smaller than the redacted source
representation (not MCP wire bytes or tokens). No source fallback was needed.
The live trace showed the explicit MCP calls, not built-in file reads or shell
commands. The temporary server entry was removed afterward; the original
client configuration was restored byte-for-byte.

This single narrow trial validates interoperability and readable source
references for that fixture, not general task accuracy, model token/billing
savings, automatic compaction, performance across models, or Codex/Claude
client interoperability.
