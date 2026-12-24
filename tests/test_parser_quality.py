import hashlib
import json
from pathlib import Path
import re
import time
import unittest

from contextcompact import parse_file_content
from contextcompact.l0_context.lexical import lexical_view


def symbol_in(signature, name):
    return re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", signature) is not None


class ParserQualityTests(unittest.TestCase):
    def test_frozen_independent_synthetic_declarations(self):
        fixture = Path(__file__).parent / "fixtures/parser_quality_synthetic.json"
        rows = json.loads(fixture.read_text(encoding="utf-8"))["files"]
        self.assertEqual(len(rows), 132)
        self.assertEqual(sum(len(f["expected"]) for f in rows), 164)
        for f in rows:
            with self.subTest(path=f["path"]):
                source = f["source"]
                self.assertEqual(hashlib.sha256(source.encode("utf-8")).hexdigest(), f["sha256"])
                spans = [s for s in parse_file_content(f["path"], source).spans if s.symbolKind != "file"]
                available = list(spans)
                matched = []
                for label in f["expected"]:
                    span = next((s for s in available if s.startLine == label["start_line"]
                                 and symbol_in(s.signature, label["name"])), None)
                    self.assertIsNotNone(span, label)
                    available.remove(span)
                    matched.append((label, span))
                for label, span in matched:
                    evidence = label.get("evidence_line")
                    if evidence is None:
                        continue
                    if span.startLine <= evidence <= span.endLine:
                        continue
                    # Some independently labelled type queries intentionally
                    # target the body of a separate receiver method. Do not
                    # inflate a syntactic type span to include another
                    # declaration merely to improve retrieval recall.
                    self.assertTrue(any(other["start_line"] > label["start_line"]
                                        and other.get("evidence_line") == evidence
                                        and other_span.startLine <= evidence <= other_span.endLine
                                        for other, other_span in matched),
                                    (label, span))
                self.assertEqual(available, [], f"unexpected declaration(s): {available}")
                self.assertTrue(all(1 <= s.startLine <= s.endLine <= len(source.splitlines()) for s in spans))

    def test_revisited_former_holdout(self):
        # Do not call this a blind test: these labels were disclosed after
        # evaluating the original frozen candidate. Preserve the labels.
        fixture = Path(__file__).parent / "fixtures/parser_quality_revisited.json"
        rows = json.loads(fixture.read_text(encoding="utf-8"))["files"]
        exact_end = total = 0
        for f in rows:
            with self.subTest(path=f["path"]):
                source = f["source"]
                self.assertEqual(hashlib.sha256(source.encode("utf-8")).hexdigest(), f["sha256"])
                spans = [s for s in parse_file_content(f["path"], source).spans if s.symbolKind != "file"]
                available = list(spans)
                for label in f["expected"]:
                    span = next((s for s in available if s.startLine == label["start_line"]
                                 and symbol_in(s.signature, label["name"])), None)
                    self.assertIsNotNone(span, label)
                    available.remove(span)
                    total += 1
                    exact_end += span.endLine == label["end_line"]
                    self.assertLessEqual(span.startLine, label["evidence_line"])
                    self.assertGreaterEqual(span.endLine, label["evidence_line"])
                self.assertEqual(available, [])
        self.assertEqual(total, 64)
        # Four original class-end labels differ by inclusion of the final
        # brace. Keep original score, not a rewritten ground truth.
        self.assertGreaterEqual(exact_end, 60)

    def test_mask_preserves_offsets(self):
        source = '/* đ comment\nclass Ghost {}\r\n*/\nconst q="hello";\n'
        mask = lexical_view(source, "typescript")
        self.assertEqual(len(mask.code), len(source))
        self.assertEqual(len(mask.no_comments), len(source))
        self.assertEqual(
            [i for i, ch in enumerate(mask.code) if ch in "\r\n"],
            [i for i, ch in enumerate(source) if ch in "\r\n"],
        )
        self.assertNotIn("Ghost", mask.code)
        self.assertNotIn("hello", mask.code)
        self.assertIn("hello", mask.no_comments)
        self.assertIn("const q", mask.code)

    def test_lexical_comments_and_strings(self):
        tick = chr(96)
        cases = {
            "comment.js": ("/*\nfunction ghost() {}\n*/\nexport function actual() { return 1; }\n", 4, "actual"),
            "template.js": ("const doc = "+tick+"\nfunction ghost() {}\n$"+"{"+tick+"inner $"+"{1}"+tick+"}\n"+tick+";\nfunction actual() {}\n", 5, "actual"),
            "raw.go": ("package p\nvar s = "+tick+"\nfunc ghost() {}\n"+tick+"\nfunc Actual() {}\n", 5, "Actual"),
            "raw.rs": ('let s = r##"\npub fn ghost() {}\n"##;\npub fn actual() {}\n', 4, "actual"),
            "nested.rs": ("/* outer\n/* inner */\npub fn ghost() {}\n*/\npub fn actual() {}\n", 5, "actual"),
            "quoted.sql": ("SELECT $$\nCREATE TABLE ghost(x int);\n$$;\nCREATE TABLE actual(x int);\n", 4, "actual"),
            "raw.cpp": ('const char* d = R"tag(\nint ghost() { return 0; }\n)tag";\nint actual() { return 1; }\n', 4, "actual"),
            "here.ps1": ('@"\nfunction Ghost { return 0 }\n"@\nfunction Actual { return 1 }\n', 4, "Actual"),
            "comment.ps1": ("<#\nfunction Ghost { return 0 }\n#>\nfunction Actual { return 1 }\n", 4, "Actual"),
        }
        for path, (source, line, name) in cases.items():
            with self.subTest(path=path):
                spans = [s for s in parse_file_content(path, source).spans if s.symbolKind != "file"]
                self.assertEqual(len(spans), 1)
                self.assertEqual(spans[0].startLine, line)
                self.assertTrue(symbol_in(spans[0].signature, name))

    def test_ts_methods_balanced_extents_and_no_local_calls(self):
        source = (
            "export class Service {\n"
            "  private async getValue<T>(\n"
            "    v: T,\n"
            "  ): Promise<T> {\n"
            "    const r = /[{}]/g;\n"
            "    helper(v);\n"
            "    return v;\n"
            "  }\n"
            "  static create(): { value: number } {\n"
            "    return {value: 1};\n"
            "  }\n"
            "  get label(): string { return 'x'; }\n"
            "  #private(): number { return 2; }\n"
            "  constructor() {}\n"
            "}\n"
        )
        result = parse_file_content("methods.ts", source)
        expected = [(1, 15, "Service"), (2, 8, "getValue"), (9, 11, "create"),
                    (12, 12, "label"), (13, 13, "#private"), (14, 14, "constructor")]
        self.assertEqual(len(result.spans), len(expected))
        for span, (start, end, name) in zip(result.spans, expected):
            self.assertEqual((span.startLine, span.endLine), (start, end))
            self.assertTrue(symbol_in(span.signature, name), span.signature)

    def test_java_csharp_package_class_and_no_fake_call(self):
        for ext in ("java", "cs"):
            with self.subTest(ext=ext):
                source = "/*\nclass Ghost {}\n*/\nclass Actual {\n  int count() {\n    return helper();\n  }\n}\n"
                result = parse_file_content("case." + ext, source)
                self.assertEqual([(s.startLine, s.endLine) for s in result.spans], [(4, 8), (5, 7)])
                self.assertTrue(symbol_in(result.spans[0].signature, "Actual"))
                self.assertTrue(symbol_in(result.spans[1].signature, "count"))

    def test_rust_lifetime_not_a_char_literal(self):
        source = "pub fn borrow<'a, 'b>(a: &'a str, b: &'b str) -> &'a str {\n a\n}\n"
        result = parse_file_content("life.rs", source)
        self.assertEqual([(s.startLine, s.endLine) for s in result.spans], [(1, 3)])
        self.assertTrue(symbol_in(result.spans[0].signature, "borrow"))

    def test_import_matches_require_and_ignores_embedded_literal(self):
        source = 'const s = "require(\\\"ghost\\\")";\nimport x from "actual";\nconst y = require("other");\n'
        result = parse_file_content("imports.js", source)
        self.assertEqual(result.imports, ["actual", "other"])

    def test_large_sparse_class_and_dense_declaration_index(self):
        # Small allowed input with many blank/comment-only lines must not
        # repeatedly scan from each line to the final member (quadratic).
        source = "class Sparse {\n" + "\n" * 16000 + "  run() { return 1; }\n}\n"
        start = time.perf_counter()
        result = parse_file_content("sparse.ts", source)
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assertEqual([(s.startLine, s.endLine) for s in result.spans],
                         [(1, 16003), (16002, 16002)])
        self.assertTrue(symbol_in(result.spans[1].signature, "run"))
        dense = "".join(f"function f_{i}() {{ /* REQ-{i} */ return {i}; }}\n"
                        for i in range(3000))
        result = parse_file_content("dense.js", dense)
        self.assertEqual(len(result.spans), 3000)
        self.assertEqual(result.spans[-1].ids, ["REQ-2999"])
        self.assertEqual(result.spans[-1].endLine, 3000)

    def test_markdown_variable_length_fences(self):
        tick = chr(96)
        source = "\n".join([
            "# Actual", tick * 4 + "markdown", tick * 3,
            "# Not a heading", tick * 4 + " still inside",
            "[fake](ghost.md)", tick * 5, "## After",
            "~~~~ language", "~~~", "# Another fake",
            "~~~~", "## Final", "[real](actual.md)", "",
        ])
        result = parse_file_content("fences.md", source)
        self.assertEqual([x.startLine for x in result.spans], [1, 8, 13])
        self.assertEqual(result.imports, ["actual.md"])

    def test_fallback_on_no_real_declaration(self):
        result = parse_file_content("empty.js", "/*\nfunction ghost() {}\n*/\n")
        self.assertEqual(len(result.spans), 1)
        self.assertEqual(result.spans[0].symbolKind, "file")


if __name__ == "__main__":
    unittest.main()
