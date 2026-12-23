"""Measure ContextCompact's local source compression on XGrok Community.

Run from ContextCompact-Core:
  python -B -m benchmarks.benchmark_xgrok --root ../xgrok-community

Reports aggregate sizes and structural coverage only; never prints source text.
No model API or source upload. Optional --tokenizer uses installed tiktoken; it may download public vocabulary once.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from contextcompact import parse_file_content

QUERY = "Inspect tunnel architecture and request routing"
FORMATS = ("ir", "toon", "markdown", "json")
KEY_SYMBOLS = (
    "XgrokAgent",
    "XgrokEdgeServer",
    "XMuxSession",
    "TrafficPolicyEngine",
    "LocalInspectorServer",
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Local checkout of public fgrok-community (formerly xgrok-community)")
    parser.add_argument("--tokenizer", choices=["o200k_base"], help="Optional local tiktoken count; first use may download public vocabulary")
    args = parser.parse_args()
    root = args.root.resolve()
    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    if package.get("name") not in {"fgrok-community", "xgrok-community"}:
        parser.error("--root must identify the FGrok Community checkout")
    source = (root / "src").resolve()
    if not source.is_relative_to(root):
        parser.error("src must be inside the checkout")

    candidates = sorted((root / "src").rglob("*.js"))
    files = []
    for path in candidates:
        relative = path.relative_to(root)
        if not path.resolve().is_relative_to(source) or any(p.startswith(".") for p in relative.parts):
            parser.error("Source path is outside src or hidden")
        if not path.is_file():
            parser.error("Source path is not a regular file")
        files.append(relative.as_posix())
    if not files:
        parser.error("No JavaScript source files found")

    texts = {path: (root / path).read_text(encoding="utf-8") for path in files}
    raw = "".join(texts.values())
    raw_bytes = len(raw.encode("utf-8"))
    encoding = None
    if args.tokenizer:
        import tiktoken
        encoding = tiktoken.get_encoding(args.tokenizer)
    spans = [span for path in files for span in parse_file_content(path, texts[path]).spans]
    for span in spans:
        if not 1 <= span.startLine <= span.endLine <= len(texts[span.relPath].splitlines()):
            raise ValueError("Extracted span points outside its source file")
    manifest = "\n".join(path + " " + hashlib.sha256((root / path).read_bytes()).hexdigest() for path in files)
    result = {
        "corpus": {
            "files": len(files),
            "raw_chars": len(raw),
            "raw_utf8_bytes": raw_bytes,
            "raw_lines": sum(len(text.splitlines()) for text in texts.values()),
            "extracted_spans": len(spans),
            "files_with_extracted_spans": len({span.relPath for span in spans}),
            "all_extracted_span_ranges_valid": True,
            "source_manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        },
        "formats": {},
    }
    if encoding:
        result["tokenizer"] = encoding.name
        result["baseline_tokens"] = len(encoding.encode(raw, disallowed_special=()))
    for mode in FORMATS:
        begin = time.perf_counter()
        proc = subprocess.run(
            [
                sys.executable, "-B", "-m", "contextcompact",
                "--root", str(root), "--query", QUERY, "--format", mode, *files,
            ],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        elapsed_ms = (time.perf_counter() - begin) * 1000
        output = proc.stdout  # subprocess text mode normalizes CRLF to LF
        packed_bytes = len(output.encode("utf-8"))
        stats = {
            "chars": len(output),
            "utf8_bytes": packed_bytes,
            "byte_reduction_percent": round(100 * (1 - packed_bytes / raw_bytes), 2),
            "process_wall_ms": round(elapsed_ms, 1),
        }
        if encoding:
            count = len(encoding.encode(output, disallowed_special=()))
            stats["tokens"] = count
            stats["token_reduction_percent"] = round(100 * (1 - count / result["baseline_tokens"]), 2)
        if mode == "ir":
            stats["file_rows"] = sum(row.startswith("@F|") for row in output.splitlines())
            stats["span_rows"] = sum(row.startswith("@S|") for row in output.splitlines())
            stats["key_symbol_present"] = {name: name in output for name in KEY_SYMBOLS}
            if stats["file_rows"] != len(files) or stats["span_rows"] != len(spans):
                raise ValueError("IR representation lost file/span records")
        elif mode == "json":
            packed = json.loads(output)
            stats["file_rows"] = len(packed["files"])
            stats["span_rows"] = len(packed["spans"])
            if stats["file_rows"] != len(files) or stats["span_rows"] != len(spans):
                raise ValueError("JSON representation lost file/span records")
        result["formats"][mode] = stats
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
