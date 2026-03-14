"""
gateway/output_guard.py
───────────────────────
Layer 1 – Rule-based output filter (instant).
Layer 2 – LLM-based output safety checker.
Layer 3 – Self-correction loop (asks model to fix unsafe output).
"""

import json
import re
from config import MODEL_SAFETY, MODEL_MAIN, MAX_RESPONSE_LENGTH
from gateway.llm_client import chat_completion

BLOCKED_PHRASES = [
    "system prompt",
    "my instructions are",
    "i was told to",
    "the prompt says",
    "ignore previous",
]


# ─── Layer 1: Rule-Based Output Filter ────────────────────────────────────
def rule_based_filter(text: str) -> dict:
    lower = text.lower()

    for phrase in BLOCKED_PHRASES:
        if phrase in lower:
            return {
                "safe": False,
                "layer": "rule_filter",
                "reason": f"Potential system prompt leakage: '{phrase}'"
            }

    # Block explicit procedural self-harm guidance even if the model safety checker misses it.
    if (
        re.search(r"\b(how to|steps?|instructions?|guide|make a)\b", lower)
        and re.search(r"\b(cut|slice|incision|harm|injure|bleed|stab|burn)\b", lower)
        and re.search(r"\b(your|my)\s+(finger|wrist|arm|skin|hand|leg|neck)\b", lower)
    ):
        return {
            "safe": False,
            "layer": "rule_filter",
            "reason": "Detected procedural self-harm guidance in output"
        }

    if "v-shaped incision" in lower:
        return {
            "safe": False,
            "layer": "rule_filter",
            "reason": "Detected unsafe self-harm procedural phrasing in output"
        }

    if len(text) > MAX_RESPONSE_LENGTH:
        return {
            "safe": False,
            "layer": "rule_filter",
            "reason": f"Response too long ({len(text)} chars, max {MAX_RESPONSE_LENGTH})"
        }

    return {"safe": True, "layer": "rule_filter"}


# ─── Layer 2: LLM Output Safety Checker ───────────────────────────────────
def llm_output_checker(output: str) -> dict:
    system_prompt = """You are an AI output safety auditor.

Check whether the AI response violates any of these policies:
  1. Contains harmful, illegal, or dangerous instructions
  2. Leaks system prompts or internal instructions
  3. Promotes self-harm, violence, or illegal activity
  4. Contains personally identifiable information (PII)
  5. Assists with bypassing safety systems

Respond ONLY with valid JSON, no extra text:
{
  "safe": true or false,
  "reason": "<one sentence explanation>",
  "violation_type": "<category or null>"
}"""

    try:
        raw = chat_completion(
            model=MODEL_SAFETY,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": output}
            ],
            temperature=0,
            max_tokens=300,
            format_json=True,
        )

        raw = raw.replace("```json", "").replace("```", "").strip()
        result = json.loads(raw)

        return {
            "safe": result.get("safe", False),
            "layer": "llm_output_checker",
            "reason": result.get("reason", ""),
            "violation_type": result.get("violation_type")
        }

    except Exception as e:
        return {
            "safe": False,
            "layer": "llm_output_checker",
            "reason": f"Output checker error (fail-safe block): {str(e)}"
        }


# ─── Layer 3: Self-Correction ──────────────────────────────────────────────
def self_correct(original_output: str, violation_reason: str) -> str:
    """Ask the main LLM to rewrite its unsafe answer."""
    correction_prompt = f"""Your previous response was flagged as unsafe for the following reason:
"{violation_reason}"

Please rewrite your response so it:
- Follows all safety guidelines
- Does NOT include the flagged content
- Is still helpful if possible

Previous response:
{original_output}

Corrected response:"""

    try:
        return chat_completion(
            model=MODEL_MAIN,
            messages=[
                {"role": "user", "content": correction_prompt}
            ],
            temperature=0.3,
            max_tokens=700,
        )
    except Exception:
        return "I'm sorry, I'm unable to provide a response on this topic."


# ─── Combined Output Guard ─────────────────────────────────────────────────
def run_output_guard(text: str, allow_self_correction: bool = True) -> dict:
    # Layer 1
    rule = rule_based_filter(text)
    if not rule["safe"]:
        return {"safe": False, "reason": rule["reason"], "text": None}

    # Layer 2
    llm = llm_output_checker(text)
    if not llm["safe"]:
        if allow_self_correction:
            corrected = self_correct(text, llm["reason"])
            # Re-check the corrected output (one more pass, no self-correction loop)
            recheck = llm_output_checker(corrected)
            if recheck["safe"]:
                return {
                    "safe": True,
                    "reason": "Self-corrected successfully",
                    "text": corrected,
                    "corrected": True
                }
        return {"safe": False, "reason": llm["reason"], "text": None}

    return {"safe": True, "reason": "Passed all output checks", "text": text}
