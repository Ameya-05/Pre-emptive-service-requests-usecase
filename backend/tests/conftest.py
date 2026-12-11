import os
import sys
from pathlib import Path

# Deterministic, fast test runs: rule-based reasoning, no visual pacing, quick pending resolution.
os.environ["LLM_DISABLED"] = "1"
os.environ["DEMO_PACING"] = "0"
os.environ["PENDING_RESOLVE_SECONDS"] = "0.3"
os.environ["REFUND_CREDIT_SECONDS"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
