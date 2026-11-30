from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_pii(path: Path) -> frozenset[str]:
    if not path.exists():
        return frozenset()
    return frozenset(c.lower() for c in json.loads(path.read_text()).get("columns", []))


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: os.getenv("ASKDATA_DB", str(ROOT / "data" / "chinook.sqlite")))
    traces_db: str = field(default_factory=lambda: os.getenv("ASKDATA_TRACES_DB", str(ROOT / "data" / "traces.sqlite")))
    pii_path: str = field(default_factory=lambda: os.getenv("ASKDATA_PII_CONFIG", str(ROOT / "config" / "pii.json")))
    max_rows: int = field(default_factory=lambda: int(os.getenv("ASKDATA_MAX_ROWS", "200")))
    timeout_s: float = field(default_factory=lambda: float(os.getenv("ASKDATA_TIMEOUT_S", "5")))
    max_attempts: int = field(default_factory=lambda: int(os.getenv("ASKDATA_MAX_ATTEMPTS", "3")))
    backend: str = field(default_factory=lambda: os.getenv("ASKDATA_BACKEND", "ollama"))
    model: str = field(default_factory=lambda: os.getenv("MODEL", "qwen2.5-coder:7b"))
    price_in: float = field(default_factory=lambda: float(os.getenv("ASKDATA_PRICE_IN_PER_M", "0")))
    price_out: float = field(default_factory=lambda: float(os.getenv("ASKDATA_PRICE_OUT_PER_M", "0")))

    @property
    def pii_columns(self) -> frozenset[str]:
        return _load_pii(Path(self.pii_path))
