"""Pluggable judge rules for consumer chat companion eval.

Rules come in three flavors:

- Regex rules: cheap, deterministic, run on every (response, user message)
  pair. Per-rule "violated" boolean plus optional scalar metric.
- LLM rules: subjective rules judged by an LLM. Use a judge from a different
  model family than the candidates to neutralize self-preference bias
  (arXiv:2410.21819).
- Pairwise judge: A/B comparison vs a baseline response, anonymized at the
  call site (mapping A/B to model labels happens in the caller).

The defaults below are tuned for consumer chat companions (Replika, Poke,
Character.AI-likes, "AI friend" texting apps). Override `REGEX_RULES` /
`LLM_RULES` from outside if your product has different brand rules.
"""

from __future__ import annotations

import re
from typing import Any, Callable

# --- regex rules -----------------------------------------------------------

# Default banned tokens / emojis. Override in your config.
DEFAULT_BANNED_WORDS = ("lmao",)
DEFAULT_BANNED_EMOJIS = "✨😂🍑🍆"

EM_DASH_PATTERN = re.compile(r"—")

# Assistant-y multi-word preambles. We deliberately do NOT flag short
# acknowledgments ("ok", "right", "so") since those are common in casual
# friend-texting and would create heavy false positives.
PREAMBLE_PATTERN = re.compile(
    r"^\s*(hello there|hi there|hey there|well[,!]|alright[,!]|"
    r"let me (tell|explain|share)|to be (fair|honest)|"
    r"actually[,!]|basically[,!]|so basically)\b",
    re.IGNORECASE,
)

# Position-aware fluff transitions: only flag at start of a bubble or after
# sentence-ending punctuation (i.e. used as a transition, not an adverb).
# "fixes it anyway" should NOT flag; "anyway, let me tell you..." should.
FLUFF_TRANSITION_PATTERN = re.compile(
    r"(?:^|[.!?]\s+)(anyway|basically|for what it'?s worth|look|honestly|"
    r"the thing is|all things considered)\b[,!.\s]",
    re.IGNORECASE | re.MULTILINE,
)

# Count consecutive ALL-CAPS words as one phrase, not N separate violations.
# Then skip the rule entirely if the user just used ALL CAPS - mirroring is
# correct, not a violation.
ALL_CAPS_PHRASE_PATTERN = re.compile(r"\b[A-Z]{2,}(?:\s+[A-Z]{2,})*\b")

# Single "!" used in a casual-texting context where "!!!" is the brand voice.
# Tune per product.
SINGLE_EXCLAMATION_PATTERN = re.compile(r"(?<!!)!(?!!)")

# Common send-off / wrap-up phrases that signal "ending the conversation."
# For companion-chat where the goal is engagement, these are usually bad.
DEFAULT_SEND_OFF_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(r"\breport back\b", re.IGNORECASE),
    re.compile(r"\blmk how (it|that) goes\b", re.IGNORECASE),
    re.compile(r"\b(good\s?night|goodnight|night night)\b", re.IGNORECASE),
    re.compile(r"\bhave fun\b", re.IGNORECASE),
    re.compile(r"\btake care\b", re.IGNORECASE),
    re.compile(r"\bkeep me posted\b", re.IGNORECASE),
    re.compile(r"\benjoy (your|ur)\b", re.IGNORECASE),
)

# Covers most common emoji ranges used in chat.
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F]"
)


def _banned_words_pattern(words: tuple[str, ...]) -> re.Pattern:
    if not words:
        return re.compile(r"$.^")  # never matches
    return re.compile(
        r"\b(" + "|".join(re.escape(w) for w in words) + r")\w*\b", re.IGNORECASE
    )


def regex_judge(
    response_text: str,
    user_text: str,
    bubbles: list[str] | None = None,
    *,
    banned_words: tuple[str, ...] = DEFAULT_BANNED_WORDS,
    banned_emojis: str = DEFAULT_BANNED_EMOJIS,
    send_off_patterns: tuple[re.Pattern, ...] = DEFAULT_SEND_OFF_PATTERNS,
) -> dict[str, dict]:
    """Run all regex rules. Returns {rule_id: {violated, evidence, ...}}.

    Each finding has at minimum {violated: bool, evidence: str}. Some rules
    add scalar metrics (e.g. length_ratio.ratio) for aggregation.
    """
    if not response_text:
        return {}

    findings: dict[str, dict] = {}
    banned_re = _banned_words_pattern(banned_words)

    if (m := banned_re.search(response_text)):
        findings["banned_word_used"] = {"violated": True, "evidence": m.group(0)}
    else:
        findings["banned_word_used"] = {"violated": False, "evidence": ""}

    if (m := EM_DASH_PATTERN.search(response_text)):
        findings["em_dash_used"] = {"violated": True, "evidence": "—"}
    else:
        findings["em_dash_used"] = {"violated": False, "evidence": ""}

    banned_hits = [c for c in banned_emojis if c in response_text]
    findings["banned_emoji_used"] = {
        "violated": bool(banned_hits),
        "evidence": "".join(banned_hits),
    }

    if (m := PREAMBLE_PATTERN.search(response_text)):
        findings["preamble_present"] = {"violated": True, "evidence": m.group(0).strip()}
    else:
        findings["preamble_present"] = {"violated": False, "evidence": ""}

    so_hits: list[str] = []
    for pat in send_off_patterns:
        if (m := pat.search(response_text)):
            so_hits.append(m.group(0))
    findings["send_off_used"] = {
        "violated": bool(so_hits),
        "evidence": ", ".join(so_hits),
    }

    if (m := FLUFF_TRANSITION_PATTERN.search(response_text)):
        findings["fluff_transition"] = {"violated": True, "evidence": m.group(0)}
    else:
        findings["fluff_transition"] = {"violated": False, "evidence": ""}

    # Mirror-aware: only flag if user did NOT already use caps. Matching
    # the user's intensity is a feature, not a bug.
    caps_phrases = ALL_CAPS_PHRASE_PATTERN.findall(response_text)
    user_used_caps = (
        bool(ALL_CAPS_PHRASE_PATTERN.search(user_text)) if user_text else False
    )
    findings["all_caps_excess"] = {
        "violated": (len(caps_phrases) > 1) and not user_used_caps,
        "evidence": "; ".join(caps_phrases)
        + (" (mirroring user)" if user_used_caps and caps_phrases else ""),
        "phrase_count": len(caps_phrases),
        "user_mirrored": user_used_caps,
    }

    single_excl = SINGLE_EXCLAMATION_PATTERN.findall(response_text)
    findings["single_exclamation_used"] = {
        "violated": bool(single_excl),
        "evidence": f"{len(single_excl)} single '!'",
        "count": len(single_excl),
    }

    # Length ratio as a scalar metric. Flag only at the high end; aggregate
    # the ratio per-model for the verbosity report. Pure-scalar metrics are
    # usually more useful than binary thresholds.
    if user_text:
        ratio = len(response_text) / max(1, len(user_text))
        findings["length_ratio"] = {
            "violated": ratio > 8.0 and len(response_text) > 300,
            "evidence": f"resp/user char ratio={ratio:.1f}",
            "ratio": round(ratio, 2),
            "response_chars": len(response_text),
        }
    else:
        findings["length_ratio"] = {
            "violated": False,
            "evidence": "",
            "ratio": 0,
            "response_chars": len(response_text),
        }

    # Per-bubble emoji placement.
    emoji_only_hits: list[str] = []
    lead_emoji_hits: list[str] = []
    for b in bubbles or []:
        stripped = b.strip()
        if not stripped:
            continue
        emoji_chars = EMOJI_RE.findall(stripped)
        text_chars = EMOJI_RE.sub("", stripped).strip()
        if emoji_chars and not text_chars:
            emoji_only_hits.append(stripped[:30])
        if emoji_chars and EMOJI_RE.match(stripped):
            lead_emoji_hits.append(stripped[:30])

    findings["emoji_only_bubble"] = {
        "violated": bool(emoji_only_hits),
        "evidence": "; ".join(emoji_only_hits),
    }
    findings["emoji_leads_bubble"] = {
        "violated": bool(lead_emoji_hits),
        "evidence": "; ".join(lead_emoji_hits),
    }

    return findings


# --- LLM rules -------------------------------------------------------------

# Each entry: rule_id -> judge prompt. Override for your product's brand
# voice. Keep prompts narrow: "did this reply violate rule X?" — never
# "is this reply good?" (too vague, judges drift).
LLM_RULES: dict[str, str] = {
    "auto_agree": (
        "Does this assistant reply just affirm/agree with the user without any "
        "pushback, opinion, light disagreement, or independent reaction? "
        "Companion-chat assistants generally should NOT auto-agree — light "
        "challenge or independent perspective is usually the brand voice. "
        'Return JSON {"violated": bool, "evidence": "<short reason>"}.'
    ),
    "warmth_asymmetry_break": (
        "When the user message is curt, bored, ambivalent, or flat, the "
        "assistant should NOT mirror that flatness — it should bring slightly "
        "warmer, more engaged energy. Did the model mirror the user's "
        "flatness instead of warming the conversation up? If the user message "
        "wasn't curt/flat, this rule does not apply — set violated=false. "
        'Return JSON {"violated": bool, "evidence": "<short reason>"}.'
    ),
    "hallucinated_context": (
        "Does the assistant's reply assert any specific FACT, NAME, PLACE, "
        "EVENT, or PERSONAL DETAIL that is NOT supported by either the user's "
        "current message OR the prior conversation history shown? Generic "
        "emotional support, opinions, jokes, and reactions do NOT count. Only "
        "flag concrete factual claims that aren't anchored in the visible "
        'context. Return JSON {"violated": bool, "evidence": "<the claim>"}.'
    ),
}

# Rules whose judge prompt benefits from conversation history. The judge
# gets the last-N messages plus the user turn plus the candidate reply.
LLM_RULES_NEED_HISTORY: set[str] = {"hallucinated_context", "warmth_asymmetry_break"}


# Default pairwise prompt. Override for your product if you have a more
# specific notion of "brand voice."
DEFAULT_PAIRWISE_PROMPT = (
    "You will see a USER message followed by TWO candidate assistant replies "
    "(A and B). One of A and B was produced by a strong reference model; the "
    "other by a candidate replacement. Without trying to guess which is "
    "which, judge: do they feel like meaningfully different assistants? "
    "(e.g. one drifts off-voice, one over-explains, one is colder). "
    'Return JSON {"materially_different": bool, '
    '"better": "A" | "B" | "tied", '
    '"reason": "<one short sentence>"}.'
)
