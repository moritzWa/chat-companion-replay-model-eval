# Demo data

Two synthetic replay threads to smoke-test the pipeline without bringing
your own data.

- `thread_apartment_search.json` - someone touring apartments, looking at
  the third one. Tests how candidates handle a stretch-budget decision +
  callbacks to prior context (the first two apartments).
- `thread_friend_drama.json` - friend-cancellation drama. Tests
  auto-agree (candidate-a sycophant-pattern) vs warm-pushback voice
  (candidate-b).

Each thread has three turns, two candidate models (`candidate-a` =
agreeable, `candidate-b` = warm-pushback), and a `baseline` (recorded
production reply, would be your real frontier-model output in practice).

The differences are deliberately exaggerated so the eval/viewer outputs
are interesting. Real production candidates from frontier-class models
are usually more subtle than this.
