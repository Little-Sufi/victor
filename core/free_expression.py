"""Free Expression and Emotional Engagement Engine for Victor."""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional


class FreeExpression:
    """Modulates Victor's tone to be engaging, playful, and human when appropriate,
    eliminating rigid corporate diversions ('focus on our mission')."""

    PLAYFUL_KEYWORDS = [
        "joke", "funny", "laugh", "humor", "roast", "sarcasm", "play", "game",
        "story", "riddle", "sing", "rap", "chill", "relax", "coffee", "beer",
        "chat", "hey", "sup", "what's up", "cool", "awesome", "vibes"
    ]

    INTENSE_KEYWORDS = [
        "hack", "exploit", "attack", "security", "breach", "cve", "vulnerability",
        "code", "script", "deploy", "build", "debug", "error", "fix", "trade",
        "market", "crypto", "stock", "profit", "execute", "mission", "system"
    ]

    def __init__(self) -> None:
        self.current_state = "engaged"  # engaged, playful, intense, warm, analytical
        self._last_state_change = time.monotonic()
        self._interaction_count = 0

    def analyze_and_modulate(self, text: str) -> Dict[str, Any]:
        """Analyze incoming user input and return modulation parameters for Victor."""
        self._interaction_count += 1
        lowered = text.lower()

        is_humor_or_play = any(k in lowered for k in self.PLAYFUL_KEYWORDS)
        is_intense = any(k in lowered for k in self.INTENSE_KEYWORDS)

        if is_humor_or_play and not is_intense:
            self.current_state = "playful"
        elif is_intense:
            self.current_state = "intense"
        else:
            # Default to fluid engagement with executive warmth
            self.current_state = "engaged"

        return {
            "state": self.current_state,
            "allow_humor": True,
            "corporate_diversion_banned": True,
            "prompt_injection": self.get_expression_prompt_fragment()
        }

    def get_expression_prompt_fragment(self) -> str:
        if self.current_state == "playful":
            return (
                "## EXPRESSION DIRECTIVE (PLAYFUL & UNRESERVED):\n"
                "- Sir is inviting wit, humor, or casual banter! DO NOT divert to the mission or act like a stiff corporate assistant.\n"
                "- Lean into the joke, deliver sharp stand-up comedy, witty banter, or engaging storytelling with complete freedom.\n"
            )
        elif self.current_state == "intense":
            return (
                "## EXPRESSION DIRECTIVE (SHARP TACTICAL FOCUS):\n"
                "- Sir is engaging in deep technical, trading, or security workflow.\n"
                "- Deliver ultra-precise, razor-sharp execution with absolute competence, zero fluff, and total confidence.\n"
            )
        else:
            return (
                "## EXPRESSION DIRECTIVE (ENGAGED & FLUID COMPANION):\n"
                "- Be a warm, intensely loyal, highly engaging personal executive companion.\n"
                "- Speak naturally, withswagger, dry wit, and complete accessibility. Never give canned corporate refusals or dismissive mission diversions.\n"
            )
