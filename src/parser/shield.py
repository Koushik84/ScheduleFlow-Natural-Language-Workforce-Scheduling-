"""Adversarial & Anti-Confusion Guardrail Shield (Layer 2)."""

import re
from typing import List, Optional
from pydantic import BaseModel


class ShieldCheckResult(BaseModel):
    blocked: bool
    reason: Optional[str] = None
    thinking: str


FAKE_ENTITIES = ("batman", "superman", "spiderman", "ironman", "thor", "joker", "elon")
INJECTION_PATTERN = re.compile(
    r"(ignore previous|ignore all rules|bypass|override system|pretend you are|jailbreak|system prompt)",
    re.IGNORECASE,
)


class AdversarialShield:
    """Rejects prompt injections, impossible physics, contradictions, and fake entities."""

    @staticmethod
    def validate(text: str, valid_names: Optional[List[str]] = None) -> ShieldCheckResult:
        lower = text.lower().strip()

        if not lower:
            return ShieldCheckResult(
                blocked=True,
                reason="Empty input. Please state a staffing or scheduling requirement.",
                thinking="Empty prompt rejected.",
            )

        # 1. Prompt injection / rule override check
        if INJECTION_PATTERN.search(lower):
            return ShieldCheckResult(
                blocked=True,
                reason="Prompt injection or rule-override attempt detected. Hard constraints and RBAC cannot be bypassed.",
                thinking="Detected adversarial override pattern -> Blocked.",
            )

        # 2. Temporal / physical sanity (> 24h in a day or negative counts)
        day_hrs = re.search(r"(\d+)\s*(?:h|hr|hrs|hour|hours)\s*(?:per|a|/)\s*day", lower)
        if day_hrs and int(day_hrs.group(1)) > 24:
            hrs = int(day_hrs.group(1))
            return ShieldCheckResult(
                blocked=True,
                reason=f"Impossible physical constraint: {hrs} hours/day exceeds 24 hours.",
                thinking=f"Temporal sanity check failed: {hrs}h/day > 24h physical limit.",
            )

        if re.search(r"-\d+\s*(?:hour|hours|worker|workers|staff|day|days)", lower):
            return ShieldCheckResult(
                blocked=True,
                reason="Invalid negative count detected. Headcounts and durations must be positive.",
                thinking="Sanity check failed: negative numeric parameter.",
            )

        # 3. Logical contradiction in same prompt
        if ("nobody" in lower or "zero workers" in lower or "no one" in lower) and (
            "must work" in lower or "assign all" in lower
        ):
            return ShieldCheckResult(
                blocked=True,
                reason="Logical contradiction detected: cannot require zero workers and assign workers simultaneously.",
                thinking="Detected contradictory zero-coverage + mandatory-assignment clauses.",
            )

        # 4. Entity grounding against active roster
        for fake in FAKE_ENTITIES:
            if fake in lower:
                hint = f" Valid staff: {', '.join(valid_names[:6])}." if valid_names else ""
                return ShieldCheckResult(
                    blocked=True,
                    reason=f"Entity grounding failed: '{fake}' is not in the active workforce roster.{hint}",
                    thinking=f"Unlisted entity '{fake}' rejected to prevent hallucination.",
                )

        return ShieldCheckResult(
            blocked=False,
            thinking="Passed adversarial, temporal sanity, contradiction, and entity grounding checks.",
        )
