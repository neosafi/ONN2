"""Environment and filesystem configuration."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    database_url: str
    api_token: str | None
    brave_api_key: str | None
    x_bearer_token: str | None
    request_timeout: float = 15.0
    max_concurrency: int = 5

    @classmethod
    def from_env(cls) -> Settings:
        base = Path(os.environ.get("CF_DATA_DIR", Path.home() / ".console-finder")).expanduser()
        db_url = os.environ.get(
            "CF_DATABASE_URL", f"sqlite:///{(base / 'console-finder.sqlite3').as_posix()}"
        )
        token = os.environ.get("CF_API_TOKEN")
        token_path = base / "api-token"
        if token is None and token_path.is_file():
            token = token_path.read_text(encoding="utf-8").strip() or None
        return cls(
            data_dir=base,
            database_url=db_url,
            api_token=token,
            brave_api_key=os.environ.get("BRAVE_API_KEY"),
            x_bearer_token=os.environ.get("X_BEARER_TOKEN"),
            request_timeout=float(os.environ.get("CF_REQUEST_TIMEOUT", "15")),
            max_concurrency=max(1, int(os.environ.get("CF_MAX_CONCURRENCY", "5"))),
        )

    def prepare(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def ensure_api_token(self) -> str:
        """Create a local API token on first initialization and keep it out of SQLite."""
        existing = os.environ.get("CF_API_TOKEN")
        if existing:
            return existing
        self.prepare()
        path = self.data_dir / "api-token"
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        token = secrets.token_urlsafe(32)
        path.write_text(token, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return token
