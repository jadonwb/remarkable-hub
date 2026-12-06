"""Configuration and paths for remarkable-hub."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    hub_home: Path
    rm_host: str
    rm_remote_xochitl: str
    ocr_base_url: str
    ocr_model: str
    ocr_fallback_url: str
    ocr_fallback_model: str
    ocr_api_key: str
    embed_model: str
    embed_dim: int
    whiteboard_url: str
    whiteboard_user: str
    whiteboard_pass: str

    @property
    def data_dir(self) -> Path:
        return self.hub_home / "data"

    @property
    def xochitl_dir(self) -> Path:
        return self.data_dir / "xochitl"

    @property
    def renders_dir(self) -> Path:
        return self.data_dir / "renders"

    @property
    def notes_dir(self) -> Path:
        return self.data_dir / "notes"

    @property
    def newspaper_dir(self) -> Path:
        return self.data_dir / "newspaper"

    @property
    def outbox_dir(self) -> Path:
        return self.data_dir / "outbox"

    @property
    def whiteboard_dir(self) -> Path:
        return self.data_dir / "whiteboard"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def feeds_config_path(self) -> Path:
        return self.hub_home / "feeds.toml"

    @property
    def db_path(self) -> Path:
        override = os.environ.get("RM_HUB_DB")
        if override:
            return Path(override).expanduser()
        return self.data_dir / "rm_hub.db"


def _load_dotenv(root: Path) -> None:
    """Load key=value pairs from <hub_home>/.env without overriding existing environment variables."""
    env_file = root / ".env"
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_settings(hub_home: Path | str | None = None) -> Settings:
    if hub_home is not None:
        root = Path(hub_home).expanduser().resolve()
    elif os.environ.get("RM_HUB_HOME"):
        root = Path(os.environ["RM_HUB_HOME"]).expanduser().resolve()
    else:
        root = Path.home() / "c" / "remarkable-hub"

    _load_dotenv(root)

    return Settings(
        hub_home=root,
        rm_host=os.environ.get("RM_HOST", "root@remarkable"),
        rm_remote_xochitl=os.environ.get(
            "RM_XOCHITL_REMOTE",
            "/home/root/.local/share/remarkable/xochitl/",
        ),
        ocr_base_url=os.environ.get("RM_OCR_BASE_URL", "http://127.0.0.1:52625/v1").rstrip("/"),
        ocr_model=os.environ.get("RM_OCR_MODEL", "qwen3vl-it:4b"),
        ocr_fallback_url=os.environ.get("RM_OCR_FALLBACK_URL", "http://127.0.0.1:13305/api/v1").rstrip("/"),
        ocr_fallback_model=os.environ.get("RM_OCR_FALLBACK_MODEL", "Qwen3-VL-8B-Instruct-GGUF"),
        ocr_api_key=os.environ.get("RM_OCR_API_KEY", "local"),
        embed_model=os.environ.get(
            "RM_EMBED_MODEL",
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        ),
        embed_dim=int(os.environ.get("RM_EMBED_DIM", "384")),
        whiteboard_url=os.environ.get("RM_WHITEBOARD_URL", "https://10.11.99.1:2001").rstrip("/"),
        whiteboard_user=os.environ.get("RM_WHITEBOARD_USER", "admin"),
        whiteboard_pass=os.environ.get("RM_WHITEBOARD_PASS", "password"),
    )
