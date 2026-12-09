"""Поиск секретов в файлах проекта.

Использование:
    python scripts/check_secrets.py            # проверить файлы, отслеживаемые git
    python scripts/check_secrets.py a.py b.py  # проверить конкретные файлы (pre-commit)
    python scripts/check_secrets.py --all      # проверить все файлы в папке

Возвращает код 1, если найден хотя бы один секрет.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (название, регулярное выражение)
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Telegram bot token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b")),
    ("Vercel token", re.compile(r"\bvcp_[A-Za-z0-9]{20,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("OpenAI/Anthropic key", re.compile(r"\b(?:sk|sk-ant)-[A-Za-z0-9_-]{20,}\b")),
    ("Private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
]

# Файлы, где допустимы заглушки и примеры
ALLOWLIST_NAMES = {".env.example", ".env.sample", ".env.template", "check_secrets.py"}
SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "__pycache__", "node_modules",
    "data", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vercel",
}
SKIP_SUFFIXES = {".pyc", ".db", ".db-wal", ".db-shm", ".png", ".jpg", ".gif", ".ico", ".zip"}

# Заглушки, которые не считаем утечкой
PLACEHOLDERS = re.compile(
    r"(?:ваш|your|change[_-]?me|placeholder|example|xxx+|test|dummy|secret|token)",
    re.IGNORECASE,
)


def git_tracked_files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT, capture_output=True, check=True,
        ).stdout.decode("utf-8", "ignore")
        return [ROOT / p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        return []


def walk_all() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        files.append(path)
    return files


def check_file(path: Path) -> list[str]:
    if path.name in ALLOWLIST_NAMES:
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    if "\x00" in text[:1000]:  # бинарный файл
        return []

    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if PLACEHOLDERS.search(line) and not re.search(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b", line):
            continue
        for label, pattern in PATTERNS:
            match = pattern.search(line)
            if not match:
                continue
            value = match.group(0)
            # Заглушки в документации вида 123456789:AA...ваш_токен не считаем
            if value.endswith("...") or "..." in value:
                continue
            findings.append(
                f"{path.relative_to(ROOT)}:{lineno}: {label} — {value[:12]}…"
            )
    return findings


def main(argv: list[str]) -> int:
    if "--all" in argv:
        files = walk_all()
    else:
        explicit = [a for a in argv[1:] if not a.startswith("--")]
        files = [Path(p) if Path(p).is_absolute() else ROOT / p for p in explicit]
        if not files:
            files = git_tracked_files() or walk_all()

    findings: list[str] = []
    for path in files:
        if path.is_file():
            findings.extend(check_file(path))

    if findings:
        print("Найдены потенциальные секреты:\n")
        for item in findings:
            print("  " + item)
        print(
            "\nУберите секреты из файлов или добавьте файл в .gitignore. "
            "Если это ложное срабатывание — расширьте ALLOWLIST_NAMES."
        )
        return 1

    print(f"Секретов не найдено (проверено файлов: {len(files)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
