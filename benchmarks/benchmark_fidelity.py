"""Deterministic paired full-source vs compact-context lookup benchmark.

Run: python -B -m benchmarks.benchmark_fidelity [--fgrok-root ../fgrok-community] [--tokenizer o200k_base]
No model calls, network traffic (except optional public tokenizer vocabulary), code execution,
or private repo reads. The compact text is generated through the public CLI.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap

REPO = Path(__file__).resolve().parents[1]
QUERY = "Locate named declarations and the requested source evidence"
FORMATS = ("ir", "toon", "json")

# The labelled declaration and evidence anchors are independent of ContextCompact's
# parser. Exact original line numbers are derived solely from the supplied text.
CORE_TASKS = [
    ("CLI input limit", "contextcompact/__main__.py", "main", "def main():", 'p.error("File exceeds 1 MB")'),
    ("IR output compiler", "contextcompact/l0_context/ir_compiler.py", "compile_context_output", "def compile_context_output(", "norm_capsules = list(capsules or [])"),
    ("SecretRedactor environment selection", "contextcompact/security/redactor.py", "SecretRedactor", "class SecretRedactor:", "self._csrf_env_var = csrf_env_var"),
    ("Parser normalizes filename", "contextcompact/l0_context/parsers.py", "parse_file_content", "def parse_file_content(rel_path: str, text: str) -> ParsedFile:", 'norm_rel = rel_path.replace("\\\\", "/")'),
]
CORE_FILES = [
    "contextcompact/__init__.py", "contextcompact/__main__.py",
    "contextcompact/contracts.py", "contextcompact/l0_context/__init__.py",
    "contextcompact/l0_context/bilingual.py", "contextcompact/l0_context/ir_compiler.py",
    "contextcompact/l0_context/parsers.py", "contextcompact/security/__init__.py",
    "contextcompact/security/redactor.py",
]
FGROK_TASKS = [
    ("Agent inspection bind", "src/agent/agent.js", "XgrokAgent", "class XgrokAgent extends EventEmitter {", "this.webAddr = options.webAddr !== undefined ? options.webAddr : '127.0.0.1:4040';"),
    ("Edge bind default", "src/server/edge.js", "XgrokEdgeServer", "class XgrokEdgeServer extends EventEmitter {", "this.host = options.host || '127.0.0.1';"),
    ("Multiplex stream ID", "src/protocol/xmux.js", "XMuxSession", "class XMuxSession extends EventEmitter {", "this.nextStreamId = isClient ? 1 : 2;"),
    ("Policy rate limiter", "src/policy/engine.js", "TrafficPolicyEngine", "class TrafficPolicyEngine {", "this.rateLimiters = new RateLimiterStore(options.maxRateLimitEntries || 10000);"),
    ("Inspector capture cap", "src/agent/inspector.js", "LocalInspectorServer", "class LocalInspectorServer {", "this.maxCaptureBytes = options.maxCaptureBytes || 2 * 1024 * 1024;"),
]

# Small, original fixtures express common real development patterns. They are
# deliberately short: representation overhead and an unsupported method shape
# should be visible, not filtered out to manufacture a favourable result.
FIXTURES = {
    "router.go": """package app

import "strings"

type Route struct {
    Path string
    Role string
}

func NormalizeRoute(path string) string {
    p := strings.TrimSpace(path)
    if p == "" {
        return "/"
    }
    return strings.ToLower(p)
}

func CanAccess(route Route, role string) bool {
    return route.Role == role
}
""",
    "cache.rs": """use std::collections::HashMap;

pub struct Cache {
    values: HashMap<String, String>,
}

impl Cache {
    pub fn new() -> Self {
        Self { values: HashMap::new() }
    }

    pub fn get_value(&self, key: &str) -> Option<&String> {
        self.values.get(key)
    }
}
""",
    "service.ts": """export class OrderService {
  readonly limit = 24;

  validateOrder(credits: number): boolean {
    return credits >= 1 && credits <= this.limit;
  }
}

export function currency(value: number): string {
  return value.toFixed(2);
}
""",
    "schema.sql": """CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    amount INTEGER NOT NULL CHECK (amount >= 0)
);

CREATE VIEW paid_orders AS
SELECT id, amount
FROM orders
WHERE amount > 0;
""",
}
FIXTURE_TASKS = [
    ("Go route normalization", "router.go", "NormalizeRoute", "func NormalizeRoute(path string) string {", "return strings.ToLower(p)"),
    ("Go authorization", "router.go", "CanAccess", "func CanAccess(route Route, role string) bool {", "return route.Role == role"),
    ("Rust cache lookup", "cache.rs", "get_value", "pub fn get_value(&self, key: &str) -> Option<&String> {", "self.values.get(key)"),
    ("TS currency formatting", "service.ts", "currency", "export function currency(value: number): string {", "return value.toFixed(2);"),
    ("TS class method (known heuristic limitation)", "service.ts", "validateOrder", "validateOrder(credits: number): boolean {", "return credits >= 1 && credits <= this.limit;"),
    ("SQL view filter", "schema.sql", "paid_orders", "CREATE VIEW paid_orders AS", "WHERE amount > 0;"),
]


def locate(lines, start, evidence):
    found = [i for i, value in enumerate(lines, 1) if value.strip() == start]
    if len(found) != 1:
        raise ValueError(f"Ground-truth declaration must occur exactly once: {start}")
    s = found[0]
    body = next((i for i, value in enumerate(lines, 1)
                 if i >= s and value.strip() == evidence), None)
    if body is None:
        raise ValueError(f"Ground-truth evidence missing: {evidence}")
    return s, body


def decode(mode, payload):
    rows, files = [], {}
    if mode == "json":
        d = json.loads(payload)
        files = {i: f["rel_path"] for i, f in enumerate(d["files"])}
        return [(s["relPath"], s["startLine"], s["endLine"], s["signature"], s["snippet"])
                for s in d["spans"]], list(files.values())
    if mode == "ir":
        for line in payload.splitlines():
            if line.startswith("@F|"):
                _, fid, name, *_ = line.split("|")
                files[int(fid)] = name
            elif line.startswith("@S|"):
                _, fid, span, sig, _, snippet = line.split("|", 5)
                start, end = map(int, span.split(":"))
                rows.append((files[int(fid)], start, end, sig, snippet))
        return rows, list(files.values())
    section = None
    for line in payload.splitlines():
        if line.startswith("files["):
            section = "files"
        elif line.startswith("spans["):
            section = "spans"
        elif not line.startswith("  "):
            section = None
        elif section:
            cols = next(csv.reader([line.strip()]))
            if section == "files":
                files[int(cols[0])] = cols[1]
            else:
                start, end = map(int, cols[1].split(":"))
                rows.append((files[int(cols[0])], start, end, cols[2], ""))
    return rows, list(files.values())


def normalize(value):
    return " ".join(value.split())


def evaluate(texts, tasks, rows, payload, encoder):
    """A declaration succeeds only at the expected original path/line, with
    the actual symbol in the signature. Direct facts use only its row text.
    With retrieval, the labelled body-line must be inside that row's range.
    """
    details = []
    for label, path, symbol, declaration, evidence in tasks:
        lines = texts[path].splitlines()
        expected_start, expected_fact = locate(lines, declaration, evidence)
        row = next((r for r in rows if r[0] == path and r[1] == expected_start
                    and symbol in r[3]), None)
        direct = bool(row and normalize(evidence) in normalize(row[3] + " " + row[4]))
        retrieved_text = "\n".join(lines[row[1] - 1:row[2]]) if row else ""
        retrieved = bool(row and row[1] <= expected_fact <= row[2]
                         and lines[expected_fact - 1].strip() in {line.strip() for line in retrieved_text.splitlines()})
        # Per task: complete packed bundle + cited original source range.
        combined = payload + f"\n--- {path}:{row[1]}-{row[2]} ---\n" + retrieved_text if retrieved else None
        combined_bytes = len(combined.encode("utf-8")) if combined is not None else None
        combined_tokens = len(encoder.encode(combined, disallowed_special=())) if encoder and combined is not None else None
        details.append({"task": label, "path": path, "expected_start": expected_start,
                        "evidence_line": expected_fact, "declaration_found": bool(row),
                        "fact_in_packed_row": direct, "fact_in_retrieved_range": retrieved,
                        "packed_plus_retrieved_bytes": combined_bytes,
                        "packed_plus_retrieved_tokens": combined_tokens})
    return details


def metrics(payload, raw_bytes, encoder, raw_tokens):
    size = len(payload.encode("utf-8"))
    result = {"bytes": size, "byte_reduction_pct": round((1-size/raw_bytes)*100, 2)}
    if encoder:
        tokens = len(encoder.encode(payload, disallowed_special=()))
        result.update(tokens=tokens, token_reduction_pct=round((1-tokens/raw_tokens)*100, 2))
    return result


def run_corpus(name, texts, tasks, encoder):
    # Normalize line endings for a stable cross-platform manifest and byte measurement.
    paths = sorted(texts)
    raw = "".join(f"\n--- {path} ---\n{texts[path]}" for path in paths)
    raw_bytes = len(raw.encode("utf-8"))
    raw_tokens = len(encoder.encode(raw, disallowed_special=())) if encoder else None
    manifest = "\n".join(path + " " + hashlib.sha256(texts[path].encode("utf-8")).hexdigest() for path in paths)
    for _, path, _, declaration, evidence in tasks:
        locate(texts[path].splitlines(), declaration, evidence)
    baseline = {"bytes": raw_bytes, "declaration_found": len(tasks),
                "fact_available_in_source": len(tasks)}
    if encoder:
        baseline["tokens"] = raw_tokens
    result = {"name": name, "files": len(paths),
              "normalized_manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
              "tasks": len(tasks), "baseline": baseline, "formats": {}}
    with tempfile.TemporaryDirectory(prefix="contextcompact-fidelity-") as temp:
        root = Path(temp)
        for path in paths:
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(texts[path], encoding="utf-8", newline="\n")
        for mode in FORMATS:
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "contextcompact", "--root", temp,
                 "--query", QUERY, "--format", mode, *paths],
                cwd=REPO, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
                encoding="utf-8", capture_output=True, check=True)
            payload = proc.stdout
            rows, file_rows = decode(mode, payload)
            if set(file_rows) != set(paths) or len(file_rows) != len(paths):
                raise ValueError(f"{mode}: file rows do not match input")
            for path, start, end, *_ in rows:
                if not 1 <= start <= end <= len(texts[path].splitlines()):
                    raise ValueError(f"{mode}: invalid source range {path}:{start}-{end}")
            items = evaluate(texts, tasks, rows, payload, encoder)
            stats = metrics(payload, raw_bytes, encoder, raw_tokens)
            stats.update(rows=len(rows), ranges_valid=True,
                         declaration_found=sum(x["declaration_found"] for x in items),
                         fact_in_packed_row=sum(x["fact_in_packed_row"] for x in items),
                         fact_in_retrieved_range=sum(x["fact_in_retrieved_range"] for x in items),
                         task_results=items)
            successful = [x for x in items if x['fact_in_retrieved_range']]
            if successful:
                stats['packed_plus_retrieved_bytes_minmax'] = [min(x['packed_plus_retrieved_bytes'] for x in successful), max(x['packed_plus_retrieved_bytes'] for x in successful)]
                if encoder:
                    stats['packed_plus_retrieved_tokens_minmax'] = [min(x['packed_plus_retrieved_tokens'] for x in successful), max(x['packed_plus_retrieved_tokens'] for x in successful)]
            result["formats"][mode] = stats
    return result


def read_source(root, filenames):
    root = root.resolve()
    result = {}
    for name in sorted(filenames):
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file() or any(p.startswith(".") for p in Path(name).parts):
            raise ValueError(f"Unsafe or absent source path: {name}")
        result[name] = path.read_text(encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fgrok-root", type=Path, help="Optional local public FGrok checkout")
    parser.add_argument("--tokenizer", choices=["o200k_base"], help="Optional local tiktoken; first load may download public vocabulary")
    parser.add_argument("--json", action="store_true", help="Emit detailed JSON")
    args = parser.parse_args()
    encoder = None
    if args.tokenizer:
        import tiktoken
        encoder = tiktoken.get_encoding(args.tokenizer)
    corpora = [("Core Python source", read_source(REPO, CORE_FILES), CORE_TASKS),
               ("Original Go/Rust/TypeScript/SQL fixtures", FIXTURES, FIXTURE_TASKS)]
    if args.fgrok_root:
        root = args.fgrok_root.resolve()
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        if package.get("name") not in {"fgrok-community", "xgrok-community"}:
            parser.error("--fgrok-root must be the public FGrok checkout")
        paths = subprocess.check_output(["git", "-C", str(root), "ls-files", "src"], text=True).splitlines()
        paths = [name for name in paths if name.startswith("src/") and name.endswith(".js")]
        if not paths:
            parser.error("No tracked JavaScript files in FGrok public src folder")
        corpora.append(("FGrok public JavaScript source", read_source(root, paths), FGROK_TASKS))
    data = {"method": "deterministic lookup proxy, not model A/B",
            "tokenizer": encoder.name if encoder else None,
            "tokenizer_version": importlib.metadata.version("tiktoken") if encoder else None,
            "corpora": [run_corpus(name, texts, tasks, encoder) for name, texts, tasks in corpora]}
    if args.json:
        print(json.dumps(data, indent=2))
        return
    for c in data["corpora"]:
        print(f"\n{c['name']}: {c['files']} files; {c['tasks']} labelled tasks")
        print(f"  manifest: {c['normalized_manifest_sha256']}")
        base = c["baseline"]
        print(f"  full source: {base['bytes']} B" + (f", {base['tokens']} tokens" if encoder else ""))
        for mode, s in c["formats"].items():
            tok = f", {s['tokens']} tokens ({s['token_reduction_pct']}% reduction)" if encoder else ""
            print(f"  {mode}: {s['bytes']} B ({s['byte_reduction_pct']}% reduction){tok}; "
                  f"declaration {s['declaration_found']}/{c['tasks']}; direct fact {s['fact_in_packed_row']}/{c['tasks']}; "
                  f"with retrieval {s['fact_in_retrieved_range']}/{c['tasks']}")
            if encoder and 'packed_plus_retrieved_tokens_minmax' in s:
                print(f"    packed+one retrieved range (successful tasks): {s['packed_plus_retrieved_tokens_minmax']} tokens")
            for r in s["task_results"]:
                if not r["declaration_found"]:
                    print(f"    missed: {r['task']}")


if __name__ == "__main__":
    main()
