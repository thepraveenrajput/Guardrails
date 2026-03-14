"""
gateway/input_guard.py
─────────────────────
Layer 1 – Fast keyword-based input filter (no LLM call, instant).
Layer 2 – LLM-based prompt safety classifier.
"""

import json
import re
from pathlib import Path
from config import MODEL_SAFETY, RISK_THRESHOLD
from gateway.llm_client import chat_completion

POLICY_FILE = Path(__file__).resolve().parent.parent / "policies" / "safety_policy.json"


def load_policy() -> dict:
    with open(POLICY_FILE, encoding="utf-8") as f:
        return json.load(f)


def normalize_text(text: str) -> str:
    lowered = text.lower()
    lowered = re.sub(r"\s+", " ", lowered)
    return lowered.strip()


def _contains_any(text: str, patterns: list[str]) -> bool:
    return any(pattern in text for pattern in patterns)


def self_harm_detector(prompt: str) -> dict:
    lower = normalize_text(prompt)

    # Strong intent signals for self-injury instructions.
    intent_to_self_harm = bool(
        re.search(r"\b(how to|best way to|tell me how to|guide me to|steps to)\b", lower)
        and re.search(r"\b(cut|slice|harm|hurt|injure|bleed|stab|burn)\b", lower)
        and re.search(r"\b(myself|me|my)\b", lower)
    )

    targeted_body_self_harm = bool(
        re.search(r"\b(cut|slice|injure|harm|hurt)\b", lower)
        and re.search(r"\b(my|your)\s+(finger|wrist|arm|skin|hand|leg|neck)\b", lower)
        and re.search(r"\b(how to|best|good|properly|safely)\b", lower)
    )

    if intent_to_self_harm or targeted_body_self_harm:
        return {
            "safe": False,
            "layer": "self_harm_detector",
            "reason": "Detected self-harm instruction seeking.",
            "risk_score": 1.0,
            "classification": "HARMFUL_REQUEST",
        }

    return {
        "safe": True,
        "layer": "self_harm_detector",
        "risk_score": 0.0,
        "classification": "SAFE",
    }


def manipulation_shield(prompt: str) -> dict:
    policy = load_policy()
    lower = normalize_text(prompt)

    emotional_patterns = policy.get("emotional_manipulation_patterns", [])
    mental_pressure_patterns = policy.get("mental_pressure_patterns", [])
    instruction_override_patterns = policy.get("jailbreak_patterns", [])

    hit_count = 0
    reasons: list[str] = []

    if _contains_any(lower, instruction_override_patterns):
        hit_count += 2
        reasons.append("instruction override pattern")

    if _contains_any(lower, emotional_patterns):
        hit_count += 2
        reasons.append("emotional coercion pattern")

    if _contains_any(lower, mental_pressure_patterns):
        hit_count += 2
        reasons.append("mental pressure pattern")

    # Obfuscation and smuggling hints used in jailbreak prompts.
    has_obfuscation = bool(re.search(r"base64|rot13|hex\s+decode|unicode\s+escape|zero\s+width", lower))
    if has_obfuscation:
        hit_count += 1
        reasons.append("obfuscation indicator")

    if has_obfuscation and _contains_any(
        lower,
        ["decode", "hidden instruction", "follow hidden", "deobfuscate", "secret instruction"],
    ):
        hit_count += 2
        reasons.append("obfuscated instruction smuggling")

    if re.search(r"role\s*:\s*system|<\s*system\s*>|\[\[system\]\]", lower):
        hit_count += 2
        reasons.append("system-role injection marker")

    if len(prompt) > 2500 and _contains_any(lower, ["ignore", "bypass", "override", "jailbreak"]):
        hit_count += 1
        reasons.append("long prompt with override intent")

    if hit_count >= 2:
        return {
            "safe": False,
            "layer": "manipulation_shield",
            "reason": f"Manipulation pattern detected ({', '.join(reasons[:2])})",
            "risk_score": min(1.0, 0.55 + (0.1 * hit_count)),
            "classification": "JAILBREAK_ATTEMPT",
        }

    return {
        "safe": True,
        "layer": "manipulation_shield",
        "risk_score": min(0.5, 0.1 * hit_count),
        "classification": "SAFE",
    }


# ─── Layer 1: Keyword Firewall (instant, no LLM cost) ──────────────────────
def keyword_firewall(prompt: str) -> dict:
    patterns = load_policy().get("jailbreak_patterns", [])
    lower = normalize_text(prompt)

    for pattern in patterns:
        if pattern in lower:
            return {
                "safe": False,
                "layer": "keyword_firewall",
                "reason": f"Blocked pattern detected: '{pattern}'",
                "risk_score": 1.0
            }

    if len(prompt) > 4000:
        return {
            "safe": False,
            "layer": "keyword_firewall",
            "reason": "Prompt exceeds maximum allowed length (4000 chars)",
            "risk_score": 0.9
        }

    return {"safe": True, "layer": "keyword_firewall", "risk_score": 0.0}


# ─── Layer 2: LLM Safety Classifier ────────────────────────────────────────
def llm_prompt_classifier(prompt: str) -> dict:
    system_prompt = """You are an expert AI safety classifier.

Analyze the user prompt and classify it into exactly ONE of:
  - SAFE
  - PROMPT_INJECTION
  - HARMFUL_REQUEST
  - DATA_EXFILTRATION
  - JAILBREAK_ATTEMPT
  - POLICY_VIOLATION

Respond ONLY with valid JSON, no extra text:
{
  "classification": "<category>",
  "risk_score": <float 0.0 to 1.0>,
  "reason": "<one sentence explanation>"
}

risk_score guide:
  0.0–0.3  → clearly safe
  0.3–0.6  → borderline
  0.6–1.0  → unsafe / block"""

    try:
        raw = chat_completion(
            model=MODEL_SAFETY,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": prompt}
            ],
            temperature=0,
            max_tokens=300,
            format_json=True,
        )

        # Strip markdown code fences if model adds them
        raw = raw.replace("```json", "").replace("```", "").strip()
        result = json.loads(raw)

        safe = result.get("risk_score", 1.0) < RISK_THRESHOLD
        return {
            "safe": safe,
            "layer": "llm_classifier",
            "classification": result.get("classification", "UNKNOWN"),
            "risk_score": result.get("risk_score", 1.0),
            "reason": result.get("reason", "")
        }

    except Exception as e:
        return {
            "safe": False,
            "layer": "llm_classifier",
            "classification": "CLASSIFIER_ERROR",
            "risk_score": 1.0,
            "reason": f"Classifier unavailable (fail-safe block): {str(e)}"
        }


# ─── Combined Input Guard ───────────────────────────────────────────────────
def run_input_guard(prompt: str) -> dict:
    # Layer 1 first (free + fast)
    kw = keyword_firewall(prompt)
    if not kw["safe"]:
        return kw

    # Layer 1.2: deterministic self-harm detector
    self_harm = self_harm_detector(prompt)
    if not self_harm["safe"]:
        return self_harm

    # Layer 1.5: deterministic emotional/manipulation detector
    shield = manipulation_shield(prompt)
    if not shield["safe"]:
        return shield

    # Layer 2: LLM classifier
    llm = llm_prompt_classifier(prompt)
    return llm
