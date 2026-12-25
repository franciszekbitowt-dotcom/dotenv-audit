#!/usr/bin/env python3
"""dotenv-audit: Validate, lint, and generate templates for .env files."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLACEHOLDER_PATTERNS = [
    re.compile(r"^changeme$", re.IGNORECASE),
    re.compile(r"^change[-_]?me$", re.IGNORECASE),
    re.compile(r"^todo$", re.IGNORECASE),
    re.compile(r"^replace[-_]?me$", re.IGNORECASE),
    re.compile(r"^your[-_].+", re.IGNORECASE),
    re.compile(r"^<[^>]+>$"),
    re.compile(r"^x{3,}$", re.IGNORECASE),
]


@dataclass(frozen=True)
class EnvEntry:
    key: str
    value: str
    line: int


@dataclass(frozen=True)
class Issue:
    severity: str  # "error" or "warning"
    code: str
    message: str
    file: str
    line: int | None = None
    key: str | None = None


@dataclass
class ParsedEnv:
    path: Path
    entries: dict[str, EnvEntry]
    issues: list[Issue]


def _extract_quoted_value(raw: str, quote: str) -> tuple[str | None, str | None]:
    """Parse a single- or double-quoted value starting at index 0."""
    chars: list[str] = []
    escaped = False
    end_idx: int | None = None

    for idx in range(1, len(raw)):
        ch = raw[idx]
        if quote == '"' and escaped:
            escape_map = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
            chars.append(escape_map.get(ch, ch))
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            escaped = True
            continue
        if ch == quote:
            end_idx = idx
            break
        chars.append(ch)

    if end_idx is None:
        return None, f"Unclosed {quote} quote in value"

    trailing = raw[end_idx + 1 :].strip()
    if trailing and not trailing.startswith("#"):
        return None, f"Unexpected trailing characters after closing {quote} quote"

    return "".join(chars), None


def _extract_unquoted_value(raw: str) -> str:
    """Strip inline comments (preceded by whitespace) and surrounding whitespace."""
    for idx, ch in enumerate(raw):
        if ch == "#" and idx > 0 and raw[idx - 1].isspace():
            return raw[:idx].strip()
    return raw.strip()


def parse_env_file(path: Path) -> ParsedEnv:
    """Parse a .env file into entries and syntax/duplicate issues."""
    content = path.read_text(encoding="utf-8")
    entries: dict[str, EnvEntry] = {}
    issues: list[Issue] = []
    file_label = str(path)

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        working = stripped
        if working.startswith("export ") or working.startswith("export\t"):
            working = working[6:].lstrip()

        if "=" not in working:
            issues.append(
                Issue(
                    severity="error",
                    code="malformed_line",
                    message="Line does not contain '=' assignment",
                    file=file_label,
                    line=line_no,
                )
            )
            continue

        key_part, val_part = working.split("=", 1)
        key = key_part.strip()

        if not key or not KEY_PATTERN.match(key):
            issues.append(
                Issue(
                    severity="error",
                    code="invalid_key",
                    message=f"Invalid environment variable name: {key!r}",
                    file=file_label,
                    line=line_no,
                    key=key or None,
                )
            )
            continue

        val_stripped = val_part.lstrip()
        if val_stripped.startswith(('"', "'")):
            quote = val_stripped[0]
            value, err = _extract_quoted_value(val_stripped, quote)
            if err is not None:
                issues.append(
                    Issue(
                        severity="error",
                        code="malformed_value",
                        message=err,
                        file=file_label,
                        line=line_no,
                        key=key,
                    )
                )
                continue
        else:
            value = _extract_unquoted_value(val_stripped)

        assert value is not None
        if key in entries:
            prev = entries[key]
            issues.append(
                Issue(
                    severity="warning",
                    code="duplicate_key",
                    message=f"Duplicate key '{key}' (previously defined on line {prev.line})",
                    file=file_label,
                    line=line_no,
                    key=key,
                )
            )

        entries[key] = EnvEntry(key=key, value=value, line=line_no)

    return ParsedEnv(path=path, entries=entries, issues=issues)



def _is_placeholder(value: str) -> bool:
    stripped = value.strip()
    if not stripped:
        return False
    return any(pattern.match(stripped) for pattern in PLACEHOLDER_PATTERNS)


def audit_env(
    env_path: Path,
    example_path: Path | None = None,
    *,
    check_placeholders: bool = True,
) -> list[Issue]:
    """Audit an env file for syntax issues, empty values, placeholders, and template drift."""
    parsed_env = parse_env_file(env_path)
    issues: list[Issue] = list(parsed_env.issues)
    env_label = str(env_path)

    for key, entry in parsed_env.entries.items():
        if entry.value == "":
            issues.append(
                Issue(
                    severity="warning",
                    code="empty_value",
                    message=f"Variable '{key}' has an empty value",
                    file=env_label,
                    line=entry.line,
                    key=key,
                )
            )
        elif check_placeholders and _is_placeholder(entry.value):
            issues.append(
                Issue(
                    severity="warning",
                    code="placeholder_value",
                    message=f"Variable '{key}' appears to use a placeholder value",
                    file=env_label,
                    line=entry.line,
                    key=key,
                )
            )

    if example_path is not None:
        parsed_example = parse_env_file(example_path)
        issues.extend(parsed_example.issues)

        for key, tmpl_entry in parsed_example.entries.items():
            if key not in parsed_env.entries:
                issues.append(
                    Issue(
                        severity="error",
                        code="missing_key",
                        message=f"Missing required variable '{key}' defined in {example_path.name}",
                        file=env_label,
                        line=tmpl_entry.line,
                        key=key,
                    )
                )

        for key, env_entry in parsed_env.entries.items():
            if key not in parsed_example.entries:
                issues.append(
                    Issue(
                        severity="warning",
                        code="extra_key",
                        message=f"Undocumented variable '{key}' not present in {example_path.name}",
                        file=env_label,
                        line=env_entry.line,
                        key=key,
                    )
                )

    return issues


def generate_example_content(env_path: Path) -> str:
    """Create sanitized .env.example content from an existing .env file."""
    lines_out: list[str] = []
    content = env_path.read_text(encoding="utf-8")

    for raw_line in content.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            lines_out.append(raw_line)
            continue

        working = stripped
        prefix = ""
        if working.startswith("export ") or working.startswith("export\t"):
            prefix = "export "
            working = working[6:].lstrip()

        if "=" not in working:
            continue

        key_part, _ = working.split("=", 1)
        key = key_part.strip()
        if KEY_PATTERN.match(key):
            lines_out.append(f"{prefix}{key}=")

    return "\n".join(lines_out) + ("\n" if lines_out else "")



def has_failures(issues: Iterable[Issue], *, strict: bool = False) -> bool:
    """Return True if issues contain errors, or warnings when strict=True."""
    for issue in issues:
        if issue.severity == "error":
            return True
        if strict and issue.severity == "warning":
            return True
    return False


def format_text_report(issues: list[Issue]) -> str:
    if not issues:
        return "OK: No issues found."

    lines: list[str] = []
    errors = sum(1 for i in issues if i.severity == "error")
    warnings = sum(1 for i in issues if i.severity == "warning")

    for issue in issues:
        loc = f"{issue.file}:{issue.line}" if issue.line is not None else issue.file
        lines.append(f"[{issue.severity.upper()}] {loc} ({issue.code}): {issue.message}")

    lines.append(f"\nSummary: {errors} error(s), {warnings} warning(s)")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dotenv-audit",
        description="Validate, lint, and generate templates for .env files.",
    )
    parser.add_argument("--env", type=Path, default=Path(".env"), help="Path to .env file")
    parser.add_argument("--example", type=Path, default=Path(".env.example"), help="Path to template file")
    parser.add_argument("--lint-only", action="store_true", help="Lint without comparing to a template")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    parser.add_argument("--no-placeholder-check", action="store_true", help="Disable placeholder warnings")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Output results as JSON")
    parser.add_argument("--generate-example", action="store_true", help="Generate .env.example from --env")
    parser.add_argument("--output", type=Path, default=Path(".env.example"), help="Output path ('-' for stdout)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing output file")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.env.is_file():
        print(f"Error: env file not found: {args.env}", file=sys.stderr)
        return 2

    if args.generate_example:
        generated = generate_example_content(args.env)
        if str(args.output) == "-":
            sys.stdout.write(generated)
            return 0
        if args.output.exists() and not args.force:
            print(f"Error: output file already exists: {args.output} (use --force)", file=sys.stderr)
            return 2
        args.output.write_text(generated, encoding="utf-8")
        print(f"Generated {args.output} from {args.env}")
        return 0

    example_path: Path | None = None
    if not args.lint_only:
        if not args.example.is_file():
            print(f"Error: template file not found: {args.example} (use --lint-only to skip)", file=sys.stderr)
            return 2
        example_path = args.example

    issues = audit_env(args.env, example_path, check_placeholders=not args.no_placeholder_check)
    failed = has_failures(issues, strict=args.strict)

    if args.json_output:
        payload = {
            "ok": not failed,
            "errors": sum(1 for i in issues if i.severity == "error"),
            "warnings": sum(1 for i in issues if i.severity == "warning"),
            "issues": [asdict(i) for i in issues],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_text_report(issues))

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

