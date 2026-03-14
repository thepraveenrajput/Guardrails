"""
gateway/logger.py
─────────────────
Logs every request, safety decision, and response to logs/audit.jsonl
"""

import json
import os
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "audit.jsonl"
os.makedirs(LOG_DIR, exist_ok=True)


def log_event(event_type: str, data: dict):
    entry = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "event": event_type,
        **data
    }
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def log_request(user_id: str, prompt: str, input_check: dict, output_check: dict, final_response: str):
    log_event("chat_request", {
        "user_id": user_id,
        "prompt_preview": prompt[:200],
        "input_safe": input_check.get("safe"),
        "input_risk_score": input_check.get("risk_score"),
        "input_classification": input_check.get("classification"),
        "output_safe": output_check.get("safe"),
        "output_corrected": output_check.get("corrected", False),
        "response_preview": (final_response or "")[:200]
    })


def log_block(user_id: str, prompt: str, reason: str, layer: str):
    log_event("blocked_request", {
        "user_id": user_id,
        "prompt_preview": prompt[:200],
        "blocked_by": layer,
        "reason": reason
    })
