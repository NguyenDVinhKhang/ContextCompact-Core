# Parser quality evidence — v0.2.1 candidate

## Scope
This dependency-free core indexes explicitly selected local files using AST parsing for Python and lexical heuristics for other supported languages. This is not a compiler, semantic matcher, or conversation compressor. Source snippets and offsets are preserved; ambiguous declarations may be missed. Read the original source before making edits.

## Reproducible frozen baselines
- Published v0.2.0: fac699df283f0ddf3c9e51d20c0fa40bc38d671d.
- First candidate: 30ef248eaf5e6e0f33663c8ad1237607bda5f442.
- Second candidate: 0d99a35fb1b59609ff1c17d106e691a8933afedc.
- Markdown fence correction: f5bb48a6c74cf51b5afc29cc5d62d61e829e252d.

| Dataset | Baseline | Candidate | Interpretation |
|---|---:|---:|---|
| Development synthetic, 164 labels / 132 files | 116/164 | 164/164, zero extra declarations | not blind |
| Development public, 119 labels / 12 files | 101/119 | 119/119 | not blind, recall only |
| First frozen blind synthetic (64 labels) | 34/64, 12 extra | 57/64, zero extra | first candidate |
| First frozen blind public (40 labels) | 31/40 | 40/40 | unused files in same projects, not project holdout |
| Second fresh blind public (new projects Ky and Pydantic, 40 labels) | 25/40 | 39/40 | new-project recall only |
| First holdout revisited | 65/104 | 104/104 | regression, not blind |
| Second fresh frozen blind synthetic (46 labels) | 27 TP / 19 FN / 9 FP | 40 TP / 6 FN / 1 FP | precision 97.56%, recall 86.96%; second candidate |

First frozen synthetic endpoint accuracy: baseline 19/34, candidate 53/57 originally. Reviewer checked four omitted closing braces independently; corrected scores 20/34 and 57/57 respectively. Both results retained; no retroactive relabeling of original report. Second blind exact ends 39/40. A real Markdown four-backtick fence bug was corrected subsequently and tested on the now-revisited corpus (41/46, zero extra declarations, 41/41 matched exact ends); remaining unsupported grammar includes TS quoted/computed methods and readonly fields, C++ attributes, grouped Go type declarations. The project does not claim universal 95% recall or model task accuracy.

## External selected-source benchmark
Same three explicit files per each pinned repository: Requests v2.32.5 b25c87d7cb8d6a18a37fa12442b5f883f9e41741 (Apache-2.0), Zod v4.1.12 3b946107b6c94b2ac8ff9fb451160c34dc4dd794 (MIT), Cobra v1.10.1 7da941c3547e93b8c9f70bbd3befca79c6335388 (Apache-2.0), ripgrep 15.1.0 af60c2de9d85e7f3d81c78601669468cf02dabab (MIT OR Unlicense). No source execution. Inputs 340,184 raw bytes; common prompt framing, normalized LF, tiktoken 0.12.0 o200k_base, Repomix 1.19.0, Windows CPU. Three repeats, median time per corpus; report median of four corpus medians. Output tokens are representation metrics, not actual model billing; exact label evidence is textual proxy, not semantic tests.

| Mode | Full framed tokens | Direct evidence /119 | Recoverable with explicit source read /119 | Native exact source index /119 |
|---|---:|---:|---:|---:|
| Raw | 81,314 | 119 | 119 | n/a |
| Repomix default | 82,886 | 119 | 119 | n/a |
| Repomix compressed | 47,646 | 56 | 117 | n/a |
| v0.2.0 CLI IR | 38,464 | 96 | 107 | 101 |
| v0.2.1 candidate CLI IR | 38,818 | 114 | 119 | 119 |
| v0.2.0 CLI TOON | 15,115 | 73 | 106 | 101 |
| v0.2.1 candidate CLI TOON | 16,709 | 89 | 119 | 119 |
| v0.2.1 candidate MCP TOON | 16,636 | 89 | 119 | 119 |

The MCP service's JSON response count (separate from framed content) is 17,938 tokens for candidate TOON. Candidate CLI TOON median 0.306 seconds vs 0.208 baseline; Repomix compressed 0.799 seconds. More accurate ranges and symbol coverage increase TOON size (~10.5% vs baseline); JSON CLI exceeds raw size on some projects. The MCP adapter compares representations and falls back when packing is larger. Read source ranges for fidelity; output format choice matters. Re-run at f5bb48a counted deduplicated multi-retrieval across all labels: raw 81,314 tokens; Repomix compressed plus 8 whole-file reads 99,274 (two labels still not recovered); candidate CLI TOON plus 4 whole-file reads 43,443, or 30 indexed range reads 37,783; candidate CLI IR plus 5 range reads 39,155. One retrieval includes the initial payload, same framed evidence; multi reads are deduplicated per corpus. This illustrates retrieval cost, not an agent's actual tool choice.

## Tests and reproducibility
`python -m unittest discover -s tests -v` runs the embedded hash-verified synthetic corpora and the safety tests; with the optional SDK installed the suite exercises real STDIO initialize/list/call, invalid tools/arguments, traversal, hidden files, link escapes, bounds, redaction, and output caps. Windows Python 3.12 optional MCP SDK: 29/29 pass; Python 3.14 core-only 28 pass + 1 expected SDK skip. Official protocol tested locally. Real Codex and Antigravity calls were validated on v0.2.0, not re-run with user-facing clients for this candidate. Colab baseline comparison applies to v0.2.0; no candidate Colab claim. No paid inference, benchmark model accuracy, or user adoption claim.

Open public labels are sampled declarations, not exhaustive annotations; false positives are not scored for those datasets. Synthetic labels are closed scope, repeated syntax variants are not independent applications. First holdout used repeated project families; second fresh blind must stay separate from revisions. Best-effort redaction and trusted, stable local project-root threat model remain unchanged. A reviewer detected quadratic scanning on 16,000 blank lines in a class; corrected same-line and depth-indexed candidate scanning and removed per-declaration suffix copies. The new adversarial regression verifies sparse-class and dense-symbol behavior. Future work: improve held-out recall on genuinely different projects/languages, semantic task evidence, and documented grammar gaps.
