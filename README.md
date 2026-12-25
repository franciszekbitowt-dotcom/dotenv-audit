# dotenv-audit

A lightweight, zero-dependency Python CLI tool to validate, lint, and generate templates for `.env` files.

## Features

- **Template comparison**: Detects missing required keys and undocumented extra keys by comparing `.env` against `.env.example`.
- **Syntax validation**: Catches malformed lines, invalid variable names, unclosed quotes, and duplicate keys.
- **Safety checks**: Flags empty values and common placeholder values (such as `CHANGEME`, `TODO`, `your_...`).
- **Template generation**: Generates a sanitized `.env.example` from an existing `.env` file while preserving comments and blank lines.
- **CI/CD ready**: Supports `--strict` mode and `--json` output with standard exit codes.

## Requirements

- Python 3.10+ (standard library only, no third-party dependencies).

## Usage

Check `.env` against `.env.example` in the current directory:

```bash
python dotenv_audit.py
```

Specify custom paths and fail on warnings (`--strict`):

```bash
python dotenv_audit.py --env .env.prod --example .env.example --strict
```

Lint a `.env` file standalone without a template:

```bash
python dotenv_audit.py --env .env --lint-only
```

Output results as JSON:

```bash
python dotenv_audit.py --json
```

Generate a sanitized `.env.example` from `.env`:

```bash
python dotenv_audit.py --generate-example --env .env --output .env.example --force
```

## Exit Codes

- `0`: Validation succeeded (no errors, and no warnings when `--strict` is enabled).
- `1`: Validation failed (errors found, or warnings found under `--strict`).
- `2`: Invalid CLI usage or missing input file.

## Running Tests

```bash
python -m unittest discover -v
```
