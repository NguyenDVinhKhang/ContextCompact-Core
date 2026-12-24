import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from contextcompact.mcp_adapter import ContextAccessError, ContextTools, MAX_FILE_BYTES


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "demo.py").write_text("def greet(name):\n    return name\n", encoding="utf-8")
        self.tools = ContextTools(self.root)

    def test_pack_metrics_fallback_and_inspect(self):
        result = self.tools.pack_context(["demo.py"], "greet", "json")
        self.assertEqual(result["selected_bytes"], len(result["content"].encode("utf-8")))
        self.assertEqual(result["selected_bytes"], min(result["source_bytes"], result["packed_bytes"]))
        self.assertTrue(result["fallback_to_source"])
        self.assertEqual(json.loads(result["content"])["files"][0]["rel_path"], "demo.py")
        self.assertEqual(result["files"], ["demo.py"])
        metrics = self.tools.compare_context(["demo.py"], "greet", "json")
        self.assertEqual(result["selected_bytes"], metrics["selected_bytes"])
        self.assertNotIn("content", metrics)
        symbol = self.tools.inspect_file("demo.py")["symbols"][0]
        self.assertIn("greet", symbol["signature"])
        self.assertEqual(symbol["start_line"], 1)

    def test_packed_candidate_with_source_references(self):
        (self.root / "large.py").write_text(
            "def calculate(value):\n" + "    # synthetic context material\n" * 500 + "    return value\n",
            encoding="utf-8",
        )
        result = self.tools.pack_context(["large.py"], "calculate", "ir")
        self.assertFalse(result["fallback_to_source"])
        self.assertIn("large.py", result["content"])
        self.assertIn("calculate", result["content"])
        self.assertLess(result["packed_bytes"], result["source_bytes"])
    def test_formats(self):
        for fmt in ("ir", "toon", "markdown", "json"):
            with self.subTest(fmt=fmt):
                result = self.tools.pack_context(["demo.py"], format=fmt)
                self.assertLessEqual(result["selected_bytes"], result["source_bytes"])

    def test_reject_sensitive_paths_and_invalid_inputs(self):
        for name in ("../demo.py", "/demo.py", "C:/demo.py", "sub\\demo.py", "demo.py:stream",
                     ".git/config", ".env", "private_key.txt", "secrets/data.py",
                     "demo.exe", "NUL.txt", "missing.py", "demo.py/../demo.py"):
            with self.subTest(name=name), self.assertRaises(ContextAccessError):
                self.tools.inspect_file(name)
        for names in ([], ["demo.py"] * 2, ["demo.py"] * 17):
            with self.assertRaises(ContextAccessError):
                self.tools.pack_context(names)
        with self.assertRaises(ContextAccessError):
            self.tools.pack_context(["demo.py"], "x" * 4097)

    def test_invalid_binary_and_large(self):
        for name, data in (
            ("invalid.py", b"\xff"),
            ("binary.txt", b"a\0b"),
            ("large.txt", b"x" * (MAX_FILE_BYTES + 1)),
            ("private.txt", b"-----BEGIN PRIVATE KEY-----\n"),
        ):
            (self.root / name).write_bytes(data)
            with self.assertRaises(ContextAccessError):
                self.tools.inspect_file(name)

    def test_exact_file_and_aggregate_limits(self):
        for name in ("one.txt", "two.txt"):
            (self.root / name).write_bytes(b"x" * MAX_FILE_BYTES)
        (self.root / "three.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.tools.inspect_file("one.txt")["input_bytes"], MAX_FILE_BYTES)
        metrics = self.tools.compare_context(["one.txt", "two.txt"])
        self.assertEqual(metrics["input_bytes"], 2 * MAX_FILE_BYTES)
        with self.assertRaises(ContextAccessError):
            self.tools.compare_context(["one.txt", "two.txt", "three.txt"])
    def test_selected_payload_cap(self):
        # Large distinct snippets make both source and the packed IR exceed
        # the output cap while remaining below the file/span input bounds.
        body = "".join(f"def f_{i}():\n    # {'x' * 250}\n    return {i}\n" for i in range(3000))
        (self.root / "large.py").write_text(body, encoding="utf-8")
        with self.assertRaisesRegex(ContextAccessError, "output exceeds"):
            self.tools.pack_context(["large.py"], format="json")

    def test_query_canary_redaction_and_nul_rejection(self):
        canary = "synthetic-query-canary-789"
        result = self.tools.pack_context(["demo.py"], query=f"password: {canary}")
        self.assertNotIn(canary, json.dumps(result))
        self.assertGreater(result["redaction_count"], 0)
        with self.assertRaises(ContextAccessError):
            self.tools.pack_context(["demo.py"], query="x\0y")

    def test_redaction(self):
        synthetic = "synthetic-test-password-12345"
        (self.root / "demo.py").write_text('PASSWORD="' + synthetic + '"\n', encoding="utf-8")
        result = self.tools.pack_context(["demo.py"])
        self.assertNotIn(synthetic, json.dumps(result))
        self.assertGreater(result["redaction_count"], 0)

    def test_windows_short_alias(self):
        if os.name != "nt":
            self.skipTest("Windows 8.3 aliases only")
        import ctypes

        self.assertEqual(self.tools.inspect_file("DEMO.PY")["file"].casefold(), "demo.py")
        with self.assertRaises(ContextAccessError):
            self.tools.pack_context(["demo.py", "DEMO.PY"])

        found_alias = False
        for basename in ("ordinary-long-example.py", "password-sensitive-example.py"):
            original = self.root / basename
            original.write_text("def sample():\n    return 1\n", encoding="utf-8")
            buf = ctypes.create_unicode_buffer(32768)
            length = ctypes.windll.kernel32.GetShortPathNameW(str(original), buf, len(buf))
            alias = Path(buf.value).name if 0 < length < len(buf) else basename
            if alias.casefold() == basename.casefold():
                continue
            found_alias = True
            with self.assertRaises(ContextAccessError):
                self.tools.inspect_file(alias)
        if not found_alias:
            self.skipTest("8.3 alias generation is disabled on this volume")

    def test_config_scalar_redaction(self):
        synthetic = "synthetic-config-secret-123"
        for name, content in (
            ("settings.yaml", "password: " + synthetic + "\n"),
            ("settings.yaml", "clientSecret: '" + synthetic + "'\n"),
            ("settings.toml", "password = \"" + synthetic + "\"\n"),
            ("demo.py", "password = \"" + synthetic + "\"\n"),
        ):
            with self.subTest(name=name, content=content):
                (self.root / name).write_text(content, encoding="utf-8")
                for fmt in ("ir", "json"):
                    result = self.tools.pack_context([name], format=fmt)
                    self.assertNotIn(synthetic, json.dumps(result))
                    self.assertGreater(result["redaction_count"], 0)
        (self.root / "settings.yaml").write_text(
            "password: |\n  " + synthetic + "\n", encoding="utf-8"
        )
        with self.assertRaises(ContextAccessError):
            self.tools.pack_context(["settings.yaml"])
        with self.assertRaises(ContextAccessError):
            self.tools.pack_context(["demo.py"], query="password: |\n  " + synthetic)

    def test_link_rejection(self):
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "external.py"
            external.write_text("secret_example = 1\n", encoding="utf-8")
            try:
                os.link(external, self.root / "hard.py")
            except OSError:
                self.skipTest("hard links unavailable")
            with self.assertRaises(ContextAccessError):
                self.tools.inspect_file("hard.py")
            try:
                (self.root / "link.py").symlink_to(external)
            except OSError:
                return
            with self.assertRaises(ContextAccessError):
                self.tools.inspect_file("link.py")


@unittest.skipUnless(importlib.util.find_spec("mcp"), "optional SDK is not installed")
class ProtocolTests(unittest.TestCase):
    def test_stdio_initialize_list_and_call(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        def data(result):
            if result.structuredContent is not None:
                return result.structuredContent
            return json.loads(result.content[0].text)

        async def verify(root):
            params = StdioServerParameters(
                command=sys.executable,
                args=["-B", "-m", "contextcompact.mcp_server", "--root", str(root)],
                cwd=str(Path(__file__).resolve().parents[1]),
            )
            async with asyncio.timeout(30), stdio_client(params) as (read, write):
                async with ClientSession(read, write) as client:
                    initialized = await client.initialize()
                    self.assertEqual(initialized.serverInfo.name, "ContextCompact")
                    listed = await client.list_tools()
                    self.assertEqual({t.name for t in listed.tools},
                                     {"pack_context", "inspect_file", "compare_context"})
                    self.assertTrue(all(t.annotations.readOnlyHint for t in listed.tools))
                    result = await client.call_tool("pack_context", {"files": ["demo.py"]})
                    self.assertFalse(result.isError)
                    self.assertIn("content", data(result))
                    result = await client.call_tool("inspect_file", {"file": "demo.py"})
                    self.assertFalse(result.isError)
                    self.assertEqual(data(result)["file"], "demo.py")
                    result = await client.call_tool("compare_context", {"files": ["demo.py"]})
                    self.assertFalse(result.isError)
                    self.assertEqual(data(result)["metric"], "utf8_payload_bytes")
                    result = await client.call_tool("inspect_file", {"file": "../demo.py"})
                    self.assertTrue(result.isError)
                    result = await client.call_tool("unknown_context_tool", {})
                    self.assertTrue(result.isError)
                    result = await client.call_tool("pack_context", {})
                    self.assertTrue(result.isError)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "demo.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
            asyncio.run(verify(root))


if __name__ == "__main__":
    unittest.main()
