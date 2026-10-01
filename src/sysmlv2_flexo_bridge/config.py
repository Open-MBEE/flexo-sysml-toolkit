"""Flexo server connection configuration.

Environment-variable plumbing shared by the committer and retriever:
``FLEXO_URL`` (server base URL, defaulting to a local instance) and
``FLEXO_API_KEY`` (bearer credential), optionally loaded from a ``.env``
file found in the package's directory hierarchy.
"""

from __future__ import annotations

import os
from pathlib import Path


DEFAULT_FLEXO_URL = "http://localhost:8080/"
"""Base URL used when ``FLEXO_URL`` is not set."""

ENV_FILE = ".env"
"""Default dotenv file name searched by :func:`load_env_from_repo_root`."""


def load_env_from_repo_root(filename: str = ENV_FILE) -> str | None:
    """Load ``KEY=VALUE`` pairs from the nearest dotenv file into the environment.

    Searches this package's directory and each parent for `filename` and
    loads the first hit. Blank lines, ``#`` comments, and lines without
    ``=`` are skipped; existing environment variables are never overwritten
    (``setdefault`` semantics). A status line is printed either way.

    Args:
        filename: Dotenv file name to look for.

    Returns:
        The path of the file that was loaded, or ``None`` when no file was
        found.
    """
    cwd = Path(__file__).resolve().parent
    for parent in [cwd] + list(cwd.parents):
        env_path = parent / filename
        if env_path.exists():
            with env_path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip())

            print(f"[ENV] Loaded environment variables from: {env_path}")
            return str(env_path)

    print("[ENV] No .env file found in repo hierarchy.")
    return None


def default_base_and_token() -> tuple[str, str]:
    """Resolve the Flexo base URL and bearer token from the environment.

    Reads ``FLEXO_URL`` (falling back to :data:`DEFAULT_FLEXO_URL`) and
    ``FLEXO_API_KEY``. The URL is normalized to end with exactly one ``/``;
    the key is prefixed with ``Bearer `` unless it already carries the
    prefix (case-insensitively).

    Returns:
        ``(base_url, bearer_token)`` ready for the HTTP client.

    Raises:
        EnvironmentError: If ``FLEXO_API_KEY`` is not set.
    """
    api_key = os.getenv("FLEXO_API_KEY")
    if not api_key:
        raise EnvironmentError("Missing FLEXO_API_KEY environment variable.")

    flexo_url = os.getenv("FLEXO_URL", DEFAULT_FLEXO_URL)
    base_url = flexo_url.rstrip("/") + "/"
    bearer_token = api_key if api_key.lower().startswith("bearer ") else f"Bearer {api_key}"
    return base_url, bearer_token
