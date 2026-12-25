import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from dotenv_audit import (
    audit_env,
    generate_example_content,
    has_failures,
    main,
    parse_env_file,
)


class DotenvAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _write(self, name: str, content: str) -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_parse_valid_entries_and_quotes(self) -> None:
        env = self._write(
            ".env",
            "# Header comment\n"
            "PORT=8080 # inline comment\n"
            'API_URL="https://example.com/#frag" # trailing comment\n'
            "export SECRET='s3cr3t#1'\n"
            "HASH_UNQUOTED=abc#123\n",
        )
        parsed = parse_env_file(env)
        self.assertEqual(parsed.issues, [])
        self.assertEqual(parsed.entries["PORT"].value, "8080")
        self.assertEqual(parsed.entries["API_URL"].value, "https://example.com/#frag")
        self.assertEqual(parsed.entries["SECRET"].value, "s3cr3t#1")
        self.assertEqual(parsed.entries["HASH_UNQUOTED"].value, "abc#123")

    def test_parse_malformed_and_duplicate_lines(self) -> None:
        env = self._write(
            ".env",
            "BAD_LINE_WITHOUT_EQUALS\n"
            "123INVALID=foo\n"
            'UNCLOSED="abc\n'
            "FOO=one\n"
            "FOO=two\n",
        )
        parsed = parse_env_file(env)
        codes = [i.code for i in parsed.issues]
        self.assertEqual(
            codes,
            ["malformed_line", "invalid_key", "malformed_value", "duplicate_key"],
        )
        self.assertEqual(parsed.entries["FOO"].value, "two")

    def test_audit_detects_missing_extra_empty_and_placeholder(self) -> None:
        example = self._write(
            ".env.example",
            "DB_HOST=\nDB_PASS=\nAPI_KEY=\n",
        )
        env = self._write(
            ".env",
            "DB_HOST=localhost\n"
            "API_KEY=your_api_key_here\n"
            "EMPTY_ONE=\n"
            "EXTRA_VAR=123\n",
        )
        issues = audit_env(env, example)
        codes = {i.code for i in issues}
        self.assertIn("missing_key", codes)
        self.assertIn("placeholder_value", codes)
        self.assertIn("empty_value", codes)
        self.assertIn("extra_key", codes)
        self.assertTrue(has_failures(issues, strict=False))

    def test_strict_mode_fails_on_warnings_only(self) -> None:
        example = self._write(".env.example", "TOKEN=\n")
        env = self._write(".env", "TOKEN=CHANGEME\n")
        issues = audit_env(env, example)
        self.assertFalse(has_failures(issues, strict=False))
        self.assertTrue(has_failures(issues, strict=True))

    def test_generate_example_sanitizes_values(self) -> None:
        env = self._write(
            ".env",
            "# App config\n"
            "PORT=3000\n"
            "export SECRET=super_secret\n",
        )
        result = generate_example_content(env)
        self.assertEqual(
            result,
            "# App config\nPORT=\nexport SECRET=\n",
        )

    def test_cli_json_and_exit_codes(self) -> None:
        example = self._write(".env.example", "APP_ENV=\n")
        env = self._write(".env", "APP_ENV=production\n")

        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["--env", str(env), "--example", str(example), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["warnings"], 0)

    def test_cli_missing_file_returns_2(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            code = main(["--env", str(self.root / "missing.env"), "--lint-only"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
