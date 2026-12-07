import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    db_path: Path
    origin: str
    services: frozenset[str] = frozenset({"order-service"})
    browser_mode: str = "off"
    operator: str = ""
    local_model: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        """An absent token keeps incident access closed while health stays public."""
        return cls(
            token=os.environ.get("OPSPILOT_OPERATOR_TOKEN", ""),
            db_path=Path(os.environ.get("OPSPILOT_DB_PATH", "opspilot.sqlite3")),
            origin=os.environ.get("OPSPILOT_ORIGIN", "http://127.0.0.1:8000"),
            browser_mode=os.environ.get("OPSPILOT_BROWSER_MODE", "off"),
            operator=os.environ.get("OPSPILOT_OPERATOR_ID", ""),
            local_model=(os.environ.get("OPSPILOT_LOCAL_MODEL") == "1"
                         and os.environ.get("OLLAMA_NO_CLOUD") == "1"),
        )
