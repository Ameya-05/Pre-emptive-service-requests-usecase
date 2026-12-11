"""Settings loaded from backend/.env (see .env.example)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Settings:
    def __init__(self) -> None:
        key = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_api_key = "" if key.startswith("gsk_your") else key
        self.groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
        self.llm_disabled = _bool("LLM_DISABLED", False)
        self.llm_timeout = _float("LLM_TIMEOUT_SECONDS", 25)
        effort = os.getenv("GROQ_REASONING_EFFORT", "medium").strip().lower()
        self.reasoning_effort = effort if effort in {"low", "medium", "high"} else None
        self.max_rate_limit_wait = _float("MAX_RATE_LIMIT_WAIT_SECONDS", 6)
        self.demo_pacing = _bool("DEMO_PACING", True)
        self.confidence_threshold = _float("CONFIDENCE_THRESHOLD", 0.75)
        self.pending_resolve_seconds = _float("PENDING_RESOLVE_SECONDS", 12)
        self.cost_per_complaint = _float("COST_PER_COMPLAINT_INR", 250)
        self.penalty_per_day = _float("PENALTY_PER_DAY_INR", 100)
        self.penalty_days_avoided = _float("PENALTY_DAYS_AVOIDED", 5)
        # Seconds between "refund sent to core banking" and "credited", so the tracker visibly moves on stage.
        self.refund_credit_seconds = _float("REFUND_CREDIT_SECONDS", 4)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.groq_api_key) and not self.llm_disabled


settings = Settings()

DEMO_MPIN = "1234"
PRIMARY_CUSTOMER = "C001"
PRIMARY_ACCOUNT = "A-PRIYA"
MAX_DAILY_LIMIT = 500000
# Refunds above this amount need a branch manager; at or below it any bank staff member can initiate them.
REFUND_MANAGER_THRESHOLD = 50000
