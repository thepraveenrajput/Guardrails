"""
gateway/rate_limiter.py
───────────────────────
Simple in-memory rate limiter.
Tracks requests per user_id within a sliding 60-second window.
"""

import time
from collections import defaultdict, deque
from config import RATE_LIMIT

# { user_id: deque of timestamps }
_request_log: dict = defaultdict(deque)


def check_rate_limit(user_id: str) -> dict:
    now = time.time()
    window = 60  # seconds
    log = _request_log[user_id]

    # Remove timestamps outside the window
    while log and log[0] < now - window:
        log.popleft()

    if len(log) >= RATE_LIMIT:
        wait = int(window - (now - log[0])) + 1
        return {
            "allowed": False,
            "reason": f"Rate limit exceeded. Try again in {wait} seconds.",
            "requests_in_window": len(log)
        }

    log.append(now)
    return {
        "allowed": True,
        "requests_in_window": len(log),
        "limit": RATE_LIMIT
    }
