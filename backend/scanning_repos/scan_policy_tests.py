import unittest

from .scan_policy import can_serve_cached_result, scan_strategy


class ScanPolicyTests(unittest.TestCase):
    def test_same_commit_uses_persisted_result(self):
        self.assertEqual(scan_strategy("abc123", "abc123"), "cached")
        self.assertTrue(
            can_serve_cached_result("abc123", "abc123", {"total_issues": 0})
        )

    def test_new_commit_always_requires_full_scan(self):
        self.assertEqual(scan_strategy("abc123", "def456"), "full")
        self.assertFalse(
            can_serve_cached_result("abc123", "def456", {"total_issues": 4})
        )

    def test_missing_result_is_not_treated_as_a_cache_hit(self):
        self.assertFalse(can_serve_cached_result("abc123", "abc123", None))

    def test_force_bypasses_same_commit_cache(self):
        self.assertEqual(scan_strategy("abc123", "abc123", force=True), "full")
        self.assertFalse(
            can_serve_cached_result(
                "abc123", "abc123", {"total_issues": 0}, force=True
            )
        )


if __name__ == "__main__":
    unittest.main()
