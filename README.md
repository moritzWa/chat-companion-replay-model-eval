# chat-companion-replay-model-eval

A small, opinionated toolkit for evaluating model swaps in consumer chat
companion products (think Replika, Character.AI-likes, [Poke](https://poke.com),
"AI friend" texting apps).

The core question this answers: **"can we replace our expensive frontier
model with a cheaper one without users noticing?"**

It pairs a side-by-side replay viewer with an attention-filter judge so a
human can do taste-based reading at scale, instead of either random-
sampling 1000+ turns or trusting an LLM judge blindly.

## Why this exists

Companion-chat quality is subjective. The literature is fairly consistent
that LLM judges drift on tone/voice and miss what users actually feel
([Svikhnushina & Pu 2024](https://arxiv.org/abs/2409.07823),
[No Free Labels](https://arxiv.org/abs/2503.05061),
[Self-Preference Bias](https://arxiv.org/abs/2410.21819)). So why have a
judge at all?

**The judge is an attention filter, not the conclusion.** When you have
1000+ replayed turns and need a human to taste-judge them, the judge tells
you which turns are interesting to read first: the ones where candidate
models materially diverge from the baseline. You still read the responses,
but you read the high-signal ones first.

See [docs/methodology.md](docs/methodology.md) for the design notes and
[docs/research_notes.md](docs/research_notes.md) for the academic
references that informed this.

## What's in the box

- **`src/judge.py`** - per-rule narrow judges + anonymized pairwise vs a
  baseline. Parallelized. GPT-class via OpenRouter by default, swap to any
  other family.
- **`src/rules.py`** - pluggable regex rules (banned words/emojis, em-dash,
  preamble, send-off, mirror-aware ALL-CAPS, position-aware fluff
  transitions, scalar length ratio, emoji placement) + default LLM rules
  (auto-agree, warmth-asymmetry, hallucinated context).
- **`src/render_replays.py`** - side-by-side iMessage-style HTML viewer.
  Sticky header, scrolling conversation history auto-scrolled to the user
  turn, N candidate columns with bubbles + rule grid + pairwise verdict.
- **Demo data** in `demo_data/replays/` so you can run the whole pipeline
  in 30 seconds without bringing your own data.

## What's NOT in the box (by design)

- **The replay generator.** Your product's reply path is too specific to
  generalize cleanly: prompt assembly, memory recall, tool definitions,
  output schema, retry logic. You bring your own. The judge + viewer
  expect a documented JSON shape (see [docs/input_schema.md](docs/input_schema.md))
  with conversation history + candidate responses + the recorded baseline.
- **A specific brand-voice rule set.** The defaults are tuned for casual-
  friend texting, but you should override `LLM_RULES` and the regex
  patterns to match your product's voice.

## Quickstart

```bash
git clone <this repo>
cd chat-companion-replay-model-eval
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export OPENROUTER_API_KEY=sk-or-...

# Run the judge over the demo replays
python src/judge.py \
  --replays-dir demo_data/replays \
  --out-dir output/judgements \
  --baseline-label baseline

# Render the side-by-side viewer
python src/render_replays.py \
  --judgements-dir output/judgements \
  --out-dir output/replays_html \
  --baseline-label baseline \
  --candidate-order candidate-a,candidate-b,baseline

open output/replays_html/index.html
```

## Bringing your own data

Your replay output needs to look like this:

```json
{
  "uid": "thread_xyz",
  "turns": [
    {
      "turn_index": 42,
      "user_text": "hey what's up",
      "conversation_history": [
        {"role": "user", "content": "..."},
        {"role": "assistant", "content": "..."}
      ],
      "recorded_baseline": {
        "bubbles": ["the response your prod system actually sent"]
      },
      "candidates": [
        {
          "label": "candidate-a",
          "bubbles": ["candidate model A's reply"],
          "duration_ms": 1234,
          "error": null
        },
        {
          "label": "candidate-b",
          "bubbles": ["candidate model B's reply"],
          "duration_ms": 800
        }
      ]
    }
  ]
}
```

See [docs/input_schema.md](docs/input_schema.md) for the full spec.

The reason `recorded_baseline` is separate from `candidates` is that you
typically already have the baseline production responses in your logs; no
need to re-generate them. Candidate responses you generate by replaying
the same user turns through alternative models with the same context.

## Pricing notes

Judge cost is dominated by LLM rule calls. With GPT-5.5 at ~$0.018 per
call, an 8-thread x 10-turn x 4-candidate run is roughly $25 (regex rules
are free; you pay for 3 LLM rules x 5 responses + 4 pairwise per turn).
Parallelized with a thread pool (`--workers 16` default).

## Limitations

- The default judge is GPT-5.5. Different model families bias differently.
  Run with `--judge-model` set to something from a different family than
  your candidates to neutralize self-preference. Spot-check the judge's
  verdicts before trusting volume numbers.
- Conversation history is windowed by char budget. For very long threads
  (300+ messages) where the relevant callback may be 100+ messages back,
  this can lose-in-the-middle. Consider a retrieval-augmented judge
  variant (FActScore / HalluSearch). Not implemented here.
- This tool surfaces interesting turns to read; it does not replace human
  reading.

## License

MIT.
