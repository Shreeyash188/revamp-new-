"""
ESLint Scanner - JavaScript/TypeScript security analysis
Supports incremental scanning via scan_files().
"""
import os
import json
import subprocess
from typing import List, Dict, Tuple, Set
from .config import logger

JS_TS_EXTENSIONS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}


class ESLintScanner:
    """
    ESLint security scanner for JavaScript/TypeScript
    """

    def __init__(self, repo_path: str):
        self.repo_path = repo_path
        self.name = "ESLint"

    def is_available(self) -> bool:
        """Check if ESLint is available"""
        try:
            subprocess.run(['npx', 'eslint', '--version'], capture_output=True, timeout=5, check=True)
            return True
        except Exception:
            return False

    def scan(self) -> Tuple[List[Dict], str]:
        """Run ESLint security scan (full repo)."""
        return self._run_eslint(targets=[self.repo_path])

    def scan_files(self, relative_paths: Set[str]) -> Tuple[List[Dict], str]:
        """
        Scan only the given JS/TS files (relative to repo_path).
        Non-existent or non-JS/TS files are silently skipped.
        """
        if not relative_paths:
            return [], ""

        if not self.is_available():
            logger.info("ESLint not available - skipping JS/TS security checks")
            return [], ""

        abs_targets: List[str] = []
        for rel in relative_paths:
            _, ext = os.path.splitext(rel.lower())
            if ext not in JS_TS_EXTENSIONS:
                continue
            abs_path = os.path.join(self.repo_path, rel.replace("/", os.sep))
            if os.path.exists(abs_path):
                abs_targets.append(abs_path)

        if not abs_targets:
            logger.info("ESLint incremental: no JS/TS files to scan")
            return [], ""

        logger.info(f"ESLint incremental: scanning {len(abs_targets)} JS/TS files")
        return self._run_eslint(targets=abs_targets)

    def _run_eslint(self, targets: List[str]) -> Tuple[List[Dict], str]:
        """Shared ESLint execution for both full and incremental scans."""
        if not self.is_available():
            logger.info("ESLint not available - skipping JS/TS security checks")
            return [], ""

        vulnerabilities = []

        try:
            logger.info("Running ESLint security scanner...")

            cmd = [
                'npx', 'eslint',
                '--no-eslintrc',
                '--format', 'json',
                '--plugin', 'security',
                '--rulesdir', '',
            ]

            if len(targets) == 1 and not os.path.isfile(targets[0]):
                cmd += ['--ext', '.js,.jsx,.ts,.tsx']

            cmd += targets

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120
            )

            if result.stdout:
                output = json.loads(result.stdout)

                for file_result in output:
                    for message in file_result.get('messages', []):
                        if message.get('ruleId', '').startswith('security/'):
                            vulnerability = {
                                'scanner': 'ESLint',
                                'rule_id': message.get('ruleId', ''),
                                'severity': 'MEDIUM' if message.get('severity') == 2 else 'LOW',
                                'message': message.get('message', ''),
                                'vulnerability_type': 'JavaScript Security Issue',
                                'location': {
                                    'file': os.path.relpath(file_result['filePath'], self.repo_path),
                                    'start_line': message.get('line', 0),
                                    'end_line': message.get('endLine', message.get('line', 0)),
                                    'start_col': message.get('column'),
                                    'end_col': message.get('endColumn')
                                },
                                'cwe': None,
                                'owasp': [],
                                'confidence': 'MEDIUM',
                                'code_snippet': None
                            }

                            vulnerabilities.append(vulnerability)

                logger.info(f"ESLint found {len(vulnerabilities)} JS/TS security issues")

        except subprocess.TimeoutExpired:
            return [], "ESLint timeout"
        except Exception as e:
            logger.warning(f"ESLint error: {e}")
            return [], str(e)

        return vulnerabilities, ""