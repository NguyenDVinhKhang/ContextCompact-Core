import unittest

from benchmarks.benchmark_fidelity import FIXTURES, FIXTURE_TASKS, run_corpus


class FidelityBenchmarkTests(unittest.TestCase):
    def test_multilanguage_cli_objective_lookup(self):
        result = run_corpus("test fixtures", FIXTURES, FIXTURE_TASKS, None)
        self.assertEqual(result["tasks"], 6)
        self.assertEqual(result["baseline"]["fact_available_in_source"], 6)
        for mode, stats in result["formats"].items():
            with self.subTest(mode=mode):
                self.assertTrue(stats["ranges_valid"])
                self.assertGreaterEqual(stats["declaration_found"], 5)
                self.assertEqual(stats["declaration_found"], stats["fact_in_retrieved_range"])
                self.assertLessEqual(stats["fact_in_packed_row"], stats["fact_in_retrieved_range"])
                self.assertIsNotNone(stats["packed_plus_retrieved_bytes_minmax"])
