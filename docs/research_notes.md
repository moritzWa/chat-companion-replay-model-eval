# Research notes

References that informed the design. Grouped by topic.

## How established companion-chat platforms evaluate

- [Character.AI: Evaluating Our Models Using Principles of Compelling Writing](https://blog.character.ai/evaluating-our-models-using-principles-of-compelling-writing/) -
  Frames the eval problem as "how do we measure something as subjective as
  a 'fun,' well-paced, engaging conversation?" Decomposes "compelling
  writing" with professional writers into objective sub-dimensions, has
  the writing team label data, then trains an LLM judge against the
  decomposed dimensions. Rubric is not published.
- [Character.AI: Inside Kaiju](https://blog.character.ai/inside-kaiju-building-conversational-models-at-scale/) -
  Production-quality signal is the in-product "swipe / regenerate / skip"
  action, treated as RLHF gold. They explicitly accept MMLU regressions
  because "we are not optimizing for AGI."
- [Character.AI: Optimizing AI Inference](https://research.character.ai/optimizing-inference/) -
  The cost-cut-vs-quality trade-off Character.AI's actually navigating.
- Replika / Inflection / Pi - essentially no published methodology.
  Companion-chat companies treat eval as a competitive moat.

## Offline vs online judging in social chat

- [Svikhnushina & Pu, "Online vs Offline: A Comparative Study of First-
  Party and Third-Party Evaluations of Social Chatbots"
  (arXiv:2409.07823)](https://arxiv.org/abs/2409.07823) - Empirically
  shows that offline third-party judging systematically misses what
  first-party users experience in social chat. GPT-4 judges can
  approximate first-party judgments only with detailed rubrics; default
  LLM-as-judge underestimates relational quality. **Most directly
  relevant paper to this problem.**
- [Gusev, "PingPong: A Benchmark for Role-Playing Language Models with
  User Emulation" (arXiv:2409.06820)](https://arxiv.org/abs/2409.06820) -
  Three-component eval: player model, interrogator (user emulator), judge
  ensemble. Multi-turn structure more relevant than single-turn
  benchmarks.

## Persona fidelity / voice consistency

- [Shin et al., "Spotting Out-of-Character Behavior: Atomic-Level
  Evaluation of Persona Fidelity"
  (arXiv:2506.19352)](https://arxiv.org/abs/2506.19352) - Decomposes
  persona into atomic statements, scores each response against each atom.
  The rigorous version of "does the model stay in voice?" Atomic
  decomposition could replace this eval's per-bubble scoring if you want
  more granularity.

## LLM-as-judge failure modes

- [Self-Preference Bias in LLM-as-a-Judge (arXiv:2410.21819)](https://arxiv.org/abs/2410.21819) -
  Judges rate outputs from their own family higher independent of human
  quality. Motivates the anonymized pairwise design and the recommendation
  to use a judge from a different family than your candidates.
- [Krumdick et al., "No Free Labels" (arXiv:2503.05061)](https://arxiv.org/abs/2503.05061) -
  Without human ground truth, judge scores correlate with stylistic
  preference, not correctness. Motivates the per-rule narrow framing
  rather than "is this good?".
- [Justice or Prejudice? Quantifying Biases in LLM-as-a-Judge
  (arXiv:2410.02736)](https://arxiv.org/abs/2410.02736) - Style bias
  (0.76-0.92 across judges) dominates position bias. Verbosity preference
  is a real and consistent confound.

## Hallucination detection in multi-turn chat

- [HalluDetect (arXiv:2509.11619)](https://arxiv.org/abs/2509.11619) -
  Multi-turn conversational hallucination detection (legal domain), F1
  ~69%. The closest published artifact to companion-chat callback-vs-
  fabrication detection.
- [HalluSearch (arXiv:2504.10168)](https://arxiv.org/abs/2504.10168) -
  Search-enhanced verification with claim splitting. Pattern to upgrade
  the `hallucinated_context` rule to retrieval-augmented per-claim if
  the windowed history isn't enough.

## Long-context judging

- [Found in the Middle: Calibrating Positional Attention
  (arXiv:2406.16008)](https://arxiv.org/abs/2406.16008) - Accuracy drops
  >30% when relevant evidence is in the middle of a long context.
  Motivates the "windowed history" choice and the caveat about long
  threads in this eval's README.

## Replay-based eval tooling (for comparison)

- [Braintrust: multi-turn scoring](https://www.braintrust.dev/blog/multi-turn-scoring) -
  Production-trace-to-test-case pipeline. Combines single-turn brand
  scorers with trace-level multi-turn scorers.
- [LangSmith: online multi-turn evals](https://docs.langchain.com/langsmith/online-evaluations-multi-turn) -
  Filter options: all messages / human+AI / first-human + last-AI.
- [DeepEval: ConversationalGEval](https://deepeval.com/docs/metrics-conversational-g-eval) -
  ConversationalTestCase with CoT eval steps over full conversations.
- [Promptfoo: chat configuration](https://www.promptfoo.dev/docs/configuration/chat/) -
  `_conversation` Nunjucks variable injects prior turns.
- [Arize Phoenix](https://github.com/Arize-ai/phoenix) - Hallucination
  evaluator is single-turn only. Outlier in the multi-turn space.

## Aggregated synthesis

The pattern that's consistent across the literature: stack imperfect
methods (human pairwise + LLM judge calibrated to humans + multi-turn
user simulators + production A/B on engagement) rather than relying on
any single robust metric. **Offline eval is necessary but not sufficient.**
Character.AI's revealed preference is that the in-product behavioral
signal (swipe rate) is the real ground truth.

This eval lives in the "make offline eval scale a human's taste judgment"
slot, not the "replace human taste judgment" slot.
