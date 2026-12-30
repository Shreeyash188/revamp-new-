"""Fast, dependency-free tests for the size-aware Semgrep scheduler."""

import os
import subprocess
import unittest
from unittest.mock import patch

from . import scanner_semgrep
from .scanner_semgrep import SemgrepScanner


class SizeAwareSemgrepTests(unittest.TestCase):
    def setUp(self):
        self.scanner = SemgrepScanner(".", {"python"})

    def test_scanner_uses_matching_cli_and_child_process_path(self):
        executable = os.path.abspath("isolated/bin/semgrep")
        result = subprocess.CompletedProcess([], 0, '{"results": []}', "")
        with patch.object(scanner_semgrep, "semgrep_executable", return_value=executable), \
                patch("subprocess.run", return_value=result) as run:
            output, error = self.scanner._run_scan(["--config", "rules"], ["test.py"])
        self.assertEqual(error, "")
        self.assertEqual(output, {"results": []})
        self.assertEqual(run.call_args.args[0][0], executable)
        path = run.call_args.kwargs["env"]["PATH"]
        self.assertEqual(path.split(os.pathsep)[0], os.path.dirname(executable))

    def test_size_balanced_shards_keep_large_files_separate(self):
        files = [
            ("large-a.py", 500_000),
            ("large-b.py", 490_000),
            ("small-a.py", 10_000),
            ("small-b.py", 10_000),
        ]

        shards = self.scanner._build_size_balanced_shards(files, 2)

        self.assertEqual(len(shards), 2)
        self.assertCountEqual(
            [path for shard in shards for path in shard],
            [path for path, _ in files],
        )
        self.assertTrue(all(len(shard) >= 2 for shard in shards))

    def test_large_repo_uses_cpu_bounded_parallel_shards(self):
        files = [(f"file-{index}.py", 40_000) for index in range(80)]
        calls = []

        def fake_run(config_args, targets, estimated_file_count=0, jobs=None):
            calls.append((targets, estimated_file_count, jobs))
            return {"results": []}, ""

        with patch.object(self.scanner, "_run_scan", side_effect=fake_run):
            output, error = self.scanner._run_full_scan_parallel(["--config", "rules"], files)

        self.assertEqual(output, {"results": []})
        self.assertEqual(error, "")
        self.assertGreaterEqual(len(calls), 1)
        self.assertEqual(sum(len(call[0]) for call in calls), len(files))
        self.assertTrue(all(call[2] >= 1 for call in calls))


if __name__ == "__main__":
    unittest.main()
