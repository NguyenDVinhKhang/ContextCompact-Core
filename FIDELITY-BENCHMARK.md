# Paired full-source vs compact-context fidelity benchmark

A reproducible **deterministic lookup proxy**, not an AI-model A/B or Claude billing experiment. It extends the original byte/token benchmark beyond single-corpus JavaScript. The actual public CLI generates IR, TOON and JSON; no source is sent to any model, no fixture code is executed, and no private projects are scanned.

## Reproduce

```sh
python -B -m benchmarks.benchmark_fidelity
python -B -m benchmarks.benchmark_fidelity --fgrok-root ../fgrok-community --tokenizer o200k_base --json
```

Python 3.12+; no dependencies without `--tokenizer`. Optional `tiktoken` first loads its public vocabulary. The FGrok option requires Git and the explicitly selected **public** FGrok checkout (the old folder name xgrok-community also works). It reads tracked JavaScript under src only. For exact figures below use the referenced public source revisions, not an evolving checkout.

The benchmark performs three different measurements:

1. **Full-source baseline:** all files with file-name separators, LF newlines; independently labelled declaration and evidence anchors are located in the source. Every baseline task has its expected evidence by construction.
2. **Packed declaration lookup:** decode the actual CLI output into file path, start/end and signature. Match each labelled declaration to its exact path and original start line, and confirm the signature contains the target symbol. Validate every range and file record against the source.
3. **Fact availability:** first check whether the exact labelled source evidence is present in the matching packed row (whitespace normalized). Then retrieve exactly that referenced span from the original source and check whether it contains the actual evidence line. Report separate counts. A missing declaration cannot pass retrieval; a later language-parser improvement can change this result. Each successful retrieval cost is independently measured as the complete packed context plus one original source range, including a path/range separator. The min–max excludes missed tasks. These are simulated input text sizes; API prompt framing, model outputs, tool calls and repeated retrieval costs are not included.

Each task requires a specific source declaration and line, not a guessed natural-language answer. Corpus/labels and exact per-task results are available with `--json`.

## Observed results (2026-12-23)

Public Core code: commit `5198f260ecc5daa2a9b6c7eb0bc65ef738d733fc`, Python source only. FGrok code: commit `88f020052d008c665bbaff9856bc6283eb5e1002`, JavaScript source only. Four original synthetic language fixtures are embedded in the benchmark script (Go, Rust, TypeScript, SQL). Local tokenizer: `tiktoken 0.13.0`, `o200k_base`. Manifest uses normalized UTF-8 LF content and each path, unlike the earlier benchmark's on-disk-byte manifest.

| Corpus | Files/tasks | Raw bytes | Raw tokens | Manifest SHA-256 |
|---|---:|---:|---:|---|
| ContextCompact public Python | 9 / 4 | 49,873 | 13,191 | `133003fb3ca6bacffb63e4d66b09f4c5acaf7fe3b977cbf2d976683cf9987f37` |
| Original Go/Rust/TS/SQL fixtures | 4 / 6 | 1,077 | 264 | `81c85cfa6f5d765fffa46514b15392c4a42389e46a7b152618cd58aa8a8ea7bc` |
| Public FGrok JavaScript | 22 / 5 | 360,418 | 93,398 | `5dcbd48e824e0870821005adb2c341abc4d7754f3cfa8267b149371800fd1d07` |

| Corpus | Format | Packed bytes | Packed tokens | Token reduction | Declarations | Direct facts | Facts with retrieval | Packed + one retrieved range, token min-max |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Core Python | IR | 8,755 | 2,546 | 80.70% | 4/4 | 0/4 | 4/4 | 2,888–4,746 |
| Core Python | TOON | 2,690 | 932 | 92.93% | 4/4 | 0/4 | 4/4 | 1,274–3,132 |
| Core Python | JSON | 25,493 | 7,248 | 45.05% | 4/4 | 1/4 | 4/4 | 7,589–9,447 |
| Mixed tiny fixtures | IR | 1,804 | 560 | **−112.12%** | 5/6 | 4/6 | 5/6 | 586–604 |
| Mixed tiny fixtures | TOON | 707 | 273 | **−3.41%** | 5/6 | 0/6 | 5/6 | 299–317 |
| Mixed tiny fixtures | JSON | 4,981 | 1,483 | **−461.74%** | 5/6 | 4/6 | 5/6 | 1,509–1,527 |
| FGrok JS | IR | 41,251 | 12,540 | 86.57% | 5/5 | 0/5 | 5/5 | 12,745–17,125 |
| FGrok JS | TOON | 12,562 | 4,428 | 95.26% | 5/5 | 0/5 | 5/5 | 4,633–9,013 |
| FGrok JS | JSON | 113,638 | 33,468 | 64.17% | 5/5 | 2/5 | 5/5 | 33,673–38,053 |

All generated file records and source ranges validated. All formats found **14/15 declarations** and retrieved **14/15 labelled facts**; direct fact coverage alone was IR 4/15, TOON 0/15, JSON 7/15. The explicit TypeScript class-method case was missed by all formats because the current signature extractor recognized the class but not that method declaration. Tiny inputs incurred expansion rather than savings. These failure cases are intentional, reported rather than hidden. Compare baseline and compact with source retrieval before deciding whether a representation is worth using. Full source is often better for tiny files and tasks requiring body details.

## Limits

This measures exact path/start-line lookup and availability of a known original source-line through recovery, **not** code semantics, patch correctness, task completion, general language accuracy, or actual Claude/Gemini token usage. Task labels are curated and not statistically representative. Retrieval assumes access to the original source and does not prove a coding agent will choose the right lookup. Regex-language span ends may be heuristic intervals rather than syntactic boundaries. The existing [Antigravity smoke test](ANTIGRAVITY_SMOKE.md) is a separate single real-agent workflow; neither this deterministic proxy nor that smoke is a controlled model A/B. A genuine model experiment would use identical task prompts, model/version/config, isolated sessions, actual API metering and an independently scored answer key across these corpora, disclosing all failures.
