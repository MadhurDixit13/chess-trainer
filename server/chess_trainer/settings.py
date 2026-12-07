"""Settings from the environment, or from .env in the project folder."""

import os
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=value lines, skipping blank lines and # comments."""
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def lichess_token(env_path: Path = ENV_PATH) -> str | None:
    """LICHESS_TOKEN from the environment, or else from .env."""
    token = os.environ.get("LICHESS_TOKEN") or read_env_file(env_path).get(
        "LICHESS_TOKEN"
    )
    return token or None
