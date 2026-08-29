"""
env.py — Minimal, dependency-free .env loader
=============================================

Loads KEY=VALUE pairs from `backend/.env` into os.environ WITHOUT overriding
vars that are already set in the real environment (so a real export/set always
wins). Handles `export ` prefixes, quotes, inline comments, blank lines and
`# comment` lines. No third-party dependency required.
"""

from __future__ import annotations

import os

_ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def load_dotenv(path: str = _ENV_PATH) -> bool:
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:  # noqa: BLE001
        return False

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        # strip surrounding quotes
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        # drop trailing inline comment (preceded by whitespace)
        for i, ch in enumerate(value):
            if ch in "#" and (i == 0 or value[i - 1].isspace()):
                value = value[:i].rstrip()
                break
        if key and not os.environ.get(key):
            os.environ[key] = value
    return True
