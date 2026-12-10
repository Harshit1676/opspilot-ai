import os
from dataclasses import dataclass, field
from pathlib import Path

from .ollama import MODEL, PINS

# Operator runtime promotion is separate from permission to benchmark a pinned model.
RUNTIME_MODELS: frozenset[str] = frozenset()

@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    db_path: Path
    origin: str
    services: frozenset[str] = frozenset({"order-service"})
    browser_mode: str = "off"
    operator: str = ""
    local_model: bool = False
    model_tag: str = MODEL

    @classmethod
    def from_env(cls) -> "Settings":
        """An absent token keeps incident access closed while health stays public."""
        tag = os.environ.get("OPSPILOT_MODEL_TAG", MODEL)
        if tag not in PINS:
            raise ValueError("Unapproved local model configuration")
        return cls(
            token=os.environ.get("OPSPILOT_OPERATOR_TOKEN", ""),
            db_path=Path(os.environ.get("OPSPILOT_DB_PATH", "opspilot.sqlite3")),
            origin=os.environ.get("OPSPILOT_ORIGIN", "http://127.0.0.1:8000"),
            browser_mode=os.environ.get("OPSPILOT_BROWSER_MODE", "off"),
            operator=os.environ.get("OPSPILOT_OPERATOR_ID", ""),
            local_model=(os.environ.get("OPSPILOT_LOCAL_MODEL") == "1"
                         and os.environ.get("OLLAMA_NO_CLOUD") == "1"
                         and tag in RUNTIME_MODELS),
            model_tag=tag,
        )
