"""Natural Language Constraint Extractor (Gemini 2.5 Thinking + Deterministic Fallback)."""

import os
import re
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field

from src.parser.shield import AdversarialShield
from src.usir.models import ConstraintRule

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class ParsedConstraintBundle(BaseModel):
    is_valid: bool = True
    confusion_detected: bool = False
    thinking: str = ""
    clarification_prompt: Optional[str] = None
    constraints: List[ConstraintRule] = Field(default_factory=list)


class ConstraintExtractor:
    """Extracts typed Pydantic ConstraintRule objects from natural language."""

    def __init__(self) -> None:
        self.api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not self.api_key and ENV_PATH.exists():
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val and val != "optional_gemini_api_key_here":
                        self.api_key = val
                        break

    def parse(self, text: str, valid_names: List[str], api_key_override: Optional[str] = None) -> ParsedConstraintBundle:
        shield = AdversarialShield.validate(text, valid_names=valid_names)
        if shield.blocked:
            return ParsedConstraintBundle(
                is_valid=False,
                confusion_detected=True,
                thinking=shield.thinking,
                clarification_prompt=shield.reason,
            )

        active_key = (api_key_override or self.api_key or "").strip()
        if active_key and active_key != "optional_gemini_api_key_here":
            try:
                return self._parse_with_gemini(text, valid_names, active_key)
            except Exception:
                pass  # Fall back cleanly to deterministic parser

        return self._parse_deterministic(text)

    def _parse_with_gemini(self, text: str, valid_names: List[str], api_key: str) -> ParsedConstraintBundle:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        sys_instruction = (
            "You are ScheduleFlow Guardian. Extract strict scheduling ConstraintRule objects from user text. "
            f"Valid workers: {', '.join(valid_names)}. "
            "Never invent workers or bypass 24h/day limits. Flag confusion_detected=true if ambiguous or contradictory."
        )
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=text,
            config=types.GenerateContentConfig(
                system_instruction=sys_instruction,
                thinking_config=types.ThinkingConfig(thinking_budget=512),
                response_mime_type="application/json",
                response_schema=ParsedConstraintBundle,
                temperature=0.1,
            ),
        )
        return ParsedConstraintBundle.model_validate_json(resp.text)

    def _parse_deterministic(self, text: str) -> ParsedConstraintBundle:
        lower = text.lower()
        rules: List[ConstraintRule] = []
        rule_idx = 1

        # Detect shift headcount requirement: e.g. "2 workers on evening shift"
        cov_match = re.search(
            r"(\d+)\s*(?:qualified\s*)?(?:worker|workers|engineer|engineers|tech|techs|people|staff|specialist|specialists)",
            lower,
        )
        shift_name = "Evening" if "evening" in lower else ("Night" if "night" in lower else ("Morning" if "morning" in lower else None))
        if cov_match:
            headcount = int(cov_match.group(1))
            rules.append(
                ConstraintRule(
                    rule_id=f"R{rule_idx}",
                    rule_type="min_coverage",
                    description=f"Require at least {headcount} workers on {shift_name or 'all'} shift(s)",
                    shift_name=shift_name,
                    value=float(headcount),
                    is_hard=True,
                )
            )
            rule_idx += 1

        # Detect max weekly days: e.g. "no more than 5 days"
        days_match = re.search(r"(?:no more than|max|maximum|cap at)\s*(\d+)\s*days?", lower)
        if days_match:
            max_days = int(days_match.group(1))
            rules.append(
                ConstraintRule(
                    rule_id=f"R{rule_idx}",
                    rule_type="max_shifts_per_week",
                    description=f"Cap every worker at <= {max_days} days per week",
                    value=float(max_days),
                    is_hard=True,
                )
            )
            rule_idx += 1

        # Detect max weekly hours: e.g. "cap at 35 hours"
        hrs_match = re.search(r"(?:cap|max|maximum|under)\s*(?:all\s*workers\s*at\s*)?(\d+)\s*(?:h|hr|hrs|hour|hours)", lower)
        if hrs_match:
            max_hrs = int(hrs_match.group(1))
            rules.append(
                ConstraintRule(
                    rule_id=f"R{rule_idx}",
                    rule_type="max_hours_per_week",
                    description=f"Cap every worker at <= {max_hrs} hours per week",
                    value=float(max_hrs),
                    is_hard=True,
                )
            )
            rule_idx += 1

        # Detect qualification / seniority trust threshold
        if "qualified" in lower or "senior" in lower or "certified" in lower:
            rules.append(
                ConstraintRule(
                    rule_id=f"R{rule_idx}",
                    rule_type="min_trust",
                    description="Require qualified/senior staff (trust_score >= 0.88)",
                    shift_name=shift_name,
                    value=0.88,
                    is_hard=True,
                )
            )
            rule_idx += 1

        if not rules:
            # Default baseline rule if prompt is general
            rules.append(
                ConstraintRule(
                    rule_id="R1",
                    rule_type="min_coverage",
                    description="Baseline coverage: at least 1 worker per Evening shift",
                    shift_name="Evening",
                    value=1.0,
                    is_hard=True,
                )
            )

        return ParsedConstraintBundle(
            is_valid=True,
            confusion_detected=False,
            thinking=f"Compiled {len(rules)} typed ConstraintRule(s) via deterministic AST parser.",
            constraints=rules,
        )
