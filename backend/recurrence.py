"""Finite recurrence projection for synthetic English descriptions. No action mapping."""

import re
from typing import Literal

Recurrence = Literal["routine", "periodic", "intermittent", "persistent", "unknown"]


def recurrence(symptom: str) -> Recurrence:
    text = symptom.casefold()
    if re.search(r"\b(no|not|never|maybe|possibly|unclear)\b", text):
        return "unknown"
    fault = re.search(
        r"\b(fail\w*|stall\w*|slow\w*|latency|delay\w*|timeouts?|unavailable|hang\w*)\b",
        text,
    )
    candidates: list[Recurrence] = []
    if fault:
        if re.search(
            r"\b(periodic\w*|every (other|second|third|fourth|fifth|\d+(?:st|nd|rd|th)?)\b)",
            text,
        ):
            candidates.append("periodic")
        if re.search(r"\b(intermittent\w*|sometimes|sporadic\w*|occasionally)\b", text):
            candidates.append("intermittent")
        if re.search(
            r"\b(persistent\w*|always|continuously|every (attempt|order|request))\b",
            text,
        ):
            candidates.append("persistent")
    elif re.search(r"\b(routine|normal\w*|scheduled|status check)\b", text):
        candidates.append("routine")
    return candidates[0] if len(candidates) == 1 else "unknown"
