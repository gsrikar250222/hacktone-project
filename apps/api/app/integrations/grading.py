"""Photo grading with a hosted vision model. The result is a suggestion: it is saved with the model name
and confidence, and the farmer can correct it (PATCH /cases/{id}/grade), which is recorded in the audit log.

  none       no AI grading (the farmer sets the split, or the FPO default is used)
  anthropic  Claude vision through the official Anthropic SDK (reads ANTHROPIC_API_KEY from the env)
"""
from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger("harvest.grading")

PROMPT = """You are grading a farmer's harvested {crop} lot from photos, for an Indian FPO that sells it the same day.
Estimate what share of the lot (by weight) falls in each grade:
- A: firm, uniform colour, no visible damage; fit for retail and hotels.
- B: small blemishes, uneven size or ripeness; fine for processing, kitchens and wholesale.
- C: soft, split, bruised or over-ripe; only for sauce, pulp or compost.
A + B + C must equal 100. Set confidence (0 to 1) to how sure you are the photos show this lot clearly; use a low
value for blurry, dark or unrelated photos. If the photos do not show {crop} at all, set usable to false.
Keep notes to one short sentence a farmer can read."""

SCHEMA = {
    "type": "object",
    "properties": {
        "usable": {"type": "boolean"},
        "A": {"type": "number"}, "B": {"type": "number"}, "C": {"type": "number"},
        "confidence": {"type": "number"},
        "notes": {"type": "string"},
    },
    "required": ["usable", "A", "B", "C", "confidence", "notes"],
    "additionalProperties": False,
}


@dataclass
class GradeResult:
    A: float
    B: float
    C: float
    confidence: float
    model: str
    notes: str


class Grader(Protocol):
    name: str

    async def grade(self, images: list[tuple[bytes, str]], crop: str) -> GradeResult | None: ...


class NoGrader:
    name = "none"

    async def grade(self, images, crop):
        return None


class FakeGrader:
    name = "fake"

    def __init__(self, result: GradeResult | None) -> None:
        self.result = result
        self.calls = 0

    async def grade(self, images, crop):
        self.calls += 1
        return self.result


def normalise(raw: dict, model: str) -> GradeResult | None:
    """Validate the model's JSON. Unusable or nonsensical answers return None (no grade is better than a wrong one)."""
    try:
        if not raw.get("usable"):
            return None
        a, b, c = (max(float(raw[k]), 0.0) for k in ("A", "B", "C"))
        conf = min(max(float(raw["confidence"]), 0.0), 1.0)
    except (KeyError, TypeError, ValueError):
        return None
    total = a + b + c
    if total <= 0 or abs(total - 100) > 5:
        return None
    a, b = round(a * 100 / total, 1), round(b * 100 / total, 1)
    return GradeResult(a, b, round(100 - a - b, 1), round(conf, 2), model, str(raw.get("notes", ""))[:200])


class ClaudeGrader:
    name = "anthropic"

    def __init__(self, model: str = "claude-opus-5-5", client=None) -> None:
        from anthropic import AsyncAnthropic
        self.model = model
        self.client = client or AsyncAnthropic()

    async def grade(self, images: list[tuple[bytes, str]], crop: str) -> GradeResult | None:
        content: list[dict] = [
            {"type": "image", "source": {"type": "base64", "media_type": ct,
                                         "data": base64.standard_b64encode(data).decode()}}
            for data, ct in images[:4]
        ]
        content.append({"type": "text", "text": PROMPT.format(crop=crop)})
        response = await self.client.beta.messages.create(
            model=self.model,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # on a policy decline the API retries on a fallback model in the same call
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
        if response.stop_reason == "refusal":
            log.warning("grading refused (%s)", getattr(response.stop_details, "category", None))
            return None
        if response.stop_reason == "max_tokens":
            return None
        text = next((b.text for b in response.content if b.type == "text"), None)
        if not text:
            return None
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            return None
        return normalise(raw, response.model)


_grader: Grader | None = None


def get_grader() -> Grader:
    global _grader
    if _grader is None:
        from ..config import get_settings
        s = get_settings()
        _grader = ClaudeGrader(s.grading_model) if s.grading_provider == "anthropic" else NoGrader()
    return _grader


def set_grader(g: Grader) -> None:
    global _grader
    _grader = g
