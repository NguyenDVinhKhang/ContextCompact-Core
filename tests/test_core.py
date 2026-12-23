import unittest, json
from contextcompact import parse_file_content, compile_context_output
from contextcompact.l0_context.bilingual import optimize_prompt_hints
class CoreTests(unittest.TestCase):
    def test_parse(self):
        result=parse_file_content("demo.py","def add(a, b):\n    return a+b\n")
        self.assertTrue(any("add" in s.signature for s in result.spans))
    def test_formats(self):
        spans=parse_file_content("demo.py","def add(a,b):\n    return a+b\n").spans
        for mode in ("ir","toon","markdown","json"):
            with self.subTest(mode=mode):
                text=compile_context_output(query="addition",user_prompt="do not change code",spans=spans,mode=mode)
                self.assertIn("add",text)
                self.assertIn("do not change code",text)
        self.assertEqual(json.loads(compile_context_output(mode="json",spans=spans))["format"],"json")
    def test_secret(self):
        secret="sk-"+"x"*30
        for mode in ("ir","toon","markdown","json"):
            self.assertNotIn(secret,compile_context_output(user_prompt=secret,mode=mode))
    def test_hints(self):
        self.assertIn("test",optimize_prompt_hints("kiem thu"))
if __name__=="__main__":
    unittest.main()
