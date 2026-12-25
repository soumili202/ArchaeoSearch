"""Settings, read from environment variables."""

import os


def database_url() -> str:
    """Return the PostgreSQL address, or stop with a clear message."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy .env.example to .env and run the "
            "command with: uv run --env-file .env ..."
        )
    return url
