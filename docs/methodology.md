# Methodology

This doc explains the design choices in the eval, with references to the
literature that informed each one.

## Why pairwise + per-rule, not "is this good?"

Single-score "rate this response 1-10" prompts produce noisy, biased
judgments. Documented failure modes in
[Krumdick et al., No Free Labels (arXiv:2503.05061)](https://arxiv.org/abs/2503.05061):
without ground truth, judge scores correlate with stylistic preference,
not correctness.

Instead we use:

- **Per-rule narrow judges** ("did this reply violate rule X?"). One
  prompt per rule. Aggregation is sum-of-violations. The judge can't
  cross-contaminate "rule X is good" with "rule Y is bad."
- **Pairwise A/B** vs a baseline. Strictly more reliable than absolute
  scoring (this is also what Chatbot Arena does), and easier for the
  judge to get right because it's a relative comparison.

## Why anonymize the pairwise judge

[Self-Preference Bias in LLM-as-a-Judge (arXiv:2410.21819)](https://arxiv.org/abs/2410.21819)
shows judges rate outputs from their own family higher independent of
quality. If we let the judge see "Claude vs DeepSeek" labels, the Claude
judge will pick Claude. So we present "Response A" / "Response B" with
A/B randomized per call, and only resolve back to model labels in our
metadata.

This won't eliminate verbosity bias or other stylistic biases, but it
neutralizes the family-of-origin one.

## Why feed the judge conversation history

[Svikhnushina & Pu, "Online vs Offline" (arXiv:2409.07823)](https://arxiv.org/abs/2409.07823)
shows that without conversation context, judges systematically miss what
users actually feel in multi-turn social chat. Specifically, callbacks to
prior context will look like hallucinations to a context-blind judge.

Concrete example: if a user has texted about chick-fil-a 12 times across
150 messages, a context-aware reply that references chick-fil-a on the
next turn will look like a fabricated specific detail to a judge that
only sees the current user message. Feeding history fixes this.

Caveat: for very long threads (300+ messages), char-budget windowing can
miss the relevant callback if it's mid-context (the "lost in the middle"
effect: [arXiv:2406.16008](https://arxiv.org/abs/2406.16008)). The
rigorous fix is retrieval-augmented per-claim judging (FActScore /
HalluSearch). Not implemented here, but called out as the next step in
the README.

## Why mirror-aware and position-aware regex rules

Early versions of this eval flagged "ALL CAPS" on assistant responses
even when the user's own message used ALL CAPS — but matching the user's
energy is correct behavior for companion chat, not a violation. So the
rule now skips itself if the user message also contained ALL CAPS.

Similarly: "anyway" used as an adverb ("does it anyway") is fine; used as
a transition ("anyway, let me tell you...") is fluff. So the regex only
matches when the word is at the start of a bubble or after sentence-
ending punctuation.

Pattern: when a rule's first version fires on cases that are actually
fine, narrow it rather than disabling it. False positives erode trust in
the whole eval.

## Why scalar metrics alongside binary violations

A binary "violated/not" on length blowup loses the gradient. If one model
has 5.5x verbosity and another has 6.6x, treating them both as "1
violation" loses real signal. So the length rule always emits the ratio
as a scalar, and we aggregate to per-model averages in the summary
(`avg ratio`, `avg chars`, `avg bubbles`, `avg ms`).

Use binary for actually binary things (banned word used yes/no, em-dash
used yes/no). Use scalar for graduated things (verbosity, latency,
bubble count, emoji count, exclamation count).

## Why a viewer that auto-scrolls to the user message

The viewer is the thing the human actually uses. The judge numbers are
prioritization, not the answer. So the viewer needs to be pleasant to
read at scale:

- iMessage-style bubbles (the medium most chat companions use).
- Scrolling conversation history on the left, auto-scrolled to the
  current user message (highlighted in yellow).
- N candidate columns on the right, all visible simultaneously, with
  bubbles + violations + pairwise verdict + latency.
- Index page sorts "flips" (candidate beat baseline) first, since those
  are the high-signal turns to read.

This is roughly the workflow Character.AI describes for their internal
quality team in
[Inside Kaiju](https://blog.character.ai/inside-kaiju-building-conversational-models-at-scale/)
and
[Evaluating Compelling Writing](https://blog.character.ai/evaluating-our-models-using-principles-of-compelling-writing/):
structured human reading at scale, with tooling to make it tractable.

## Open question: how to scale further

If you have hundreds of threads to evaluate and you don't have time to
read all of them, the realistic upper bound is "read the flips, sample
the holds and draws." This eval supports that workflow. For more rigor,
the next step is retrieval-augmented per-claim hallucination judging and
a small human-labeled golden set (~200-500 turns at Cohen's κ ≥ 0.7) to
calibrate the judge. Both are open follow-ups.
