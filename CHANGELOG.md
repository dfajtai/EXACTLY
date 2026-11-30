# Changelog

All notable changes to this project are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
versioning follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Project restart in Python 3.12 with planning documents:
  `README.md`, `ARCHITECTURE.md`, `CHANGELOG.md`.
- `requirements.txt` (runtime), `requirements-dev.txt` (tests, lint, Nuitka)
  and `pyproject.toml` (ruff, mypy, pytest configuration only).
- New `.gitignore` for Python, Nuitka output and local databases.

### Changed

- The previous C# / Avalonia code base was moved to the
  `archive/csharp-avalonia` branch (tag `archive-csharp-avalonia`).
  `main` starts from an empty history.
