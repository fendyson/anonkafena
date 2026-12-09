"""Устанавливает git-хуки проекта (защита от коммита секретов).

Запуск: python scripts/install_hooks.py
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if not (ROOT / ".git").exists():
        print("Это не git-репозиторий. Сначала выполните: git init")
        return 1

    hook = ROOT / ".githooks" / "pre-commit"
    if not hook.exists():
        print(f"Не найден {hook}")
        return 1

    # На Unix-подобных системах хуку нужен бит выполнения
    mode = hook.stat().st_mode
    hook.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    subprocess.run(
        ["git", "config", "core.hooksPath", ".githooks"], cwd=ROOT, check=True
    )
    print("Готово: git использует .githooks/pre-commit")
    print("Теперь .env и токены не попадут в коммит.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
