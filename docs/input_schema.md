# Input schema

Each replay file is a JSON document at `replays/{thread_id}.json`.

## Top level

```json
{
  "uid": "thread_xyz",
  "turns": [ /* one entry per user turn you want to evaluate */ ]
}
```

- **`uid`** (string, required) - unique thread identifier. Used as the
  judgement filename and shown in the viewer.
- **`turns`** (array, required) - one entry per replayed user turn.

## Per-turn entry

```json
{
  "turn_index": 42,
  "user_text": "hey what's up",
  "conversation_history": [
    {"role": "user", "content": "earlier user message"},
    {"role": "assistant", "content": "earlier assistant reply"}
  ],
  "recorded_baseline": {
    "bubbles": ["the response your prod system actually sent"]
  },
  "candidates": [
    {
      "label": "candidate-a",
      "bubbles": ["candidate A's reply"],
      "duration_ms": 1234,
      "error": null
    }
  ]
}
```

- **`turn_index`** (int, optional but recommended) - position of this turn
  in the original thread. Used as a display tag and tiebreaker for sort
  order in the viewer.
- **`user_text`** (string, required) - the user's message that the
  candidates are replying to.
- **`conversation_history`** (array, optional but strongly recommended) -
  prior messages in role/content shape. The judge uses this for
  history-aware rules like hallucination detection. Without it, the judge
  will false-positive on legitimate callbacks to prior context.
- **`recorded_baseline`** (object, optional) - the production response
  that actually got sent to the user. Used as the comparison anchor for
  pairwise judging. If absent, pairwise calls are skipped.
- **`candidates`** (array, required) - candidate model responses.

## Per-candidate entry

```json
{
  "label": "candidate-a",
  "bubbles": ["chunk 1", "chunk 2"],
  "duration_ms": 1234,
  "error": null
}
```

- **`label`** (string, required) - candidate identifier. Used as the
  column header in the viewer and the key for pairwise aggregation. Keep
  it short and identifying (e.g. `"deepseek-v4-pro"`, `"glm-5.1@default"`,
  `"glm-5.1@brand-prompt"`).
- **`bubbles`** (array of strings, required) - the candidate's response,
  split into individual bubbles if your product supports multi-bubble
  replies (Hallie/Poke-style). For single-bubble products, just pass a
  one-element list.
- **`duration_ms`** (int, optional) - generation latency. Aggregated into
  per-model averages.
- **`error`** (string or null, optional) - if generation failed, the
  error message. Empty `bubbles` + non-null `error` skips judging for
  that candidate.

## Why this shape

The split between `recorded_baseline` and `candidates` reflects that you
typically already have the baseline production responses in your logs.
The eval doesn't need you to re-generate them (and re-generating them
would be subtly different anyway, because of nondeterminism and prompt-
caching effects). Just point the eval at the recorded responses.

For an additional baseline that you DO want to re-generate (e.g.
re-running your current model with `temperature=0` for a deterministic
control), just include it as another entry in `candidates` with whatever
label you want.
