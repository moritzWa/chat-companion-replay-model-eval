"""Run the eval over replay JSON files.

Input: `replays/*.json`, each in the shape documented in docs/input_schema.md.
Output:
- `judgements/{thread_id}.json`: per-turn judgments with rule findings +
  pairwise verdicts.
- stdout: per-model violation table, scalar averages, pairwise tally.

Design notes:
- Judge is GPT-class via OpenRouter by default. Use a different model family
  from your candidates to neutralize self-preference bias (arXiv:2410.21819).
- Pairwise calls are anonymized: judge sees "Response A" / "Response B"
  with A/B randomized per call. Model-label mapping stays in metadata.
- Each judge call is one (response, rule) — never bundle rules into one
  call. Bundling lets a poor verdict on rule X contaminate rule Y.
- Per-turn jobs (rule + pairwise) run in a thread pool. Tune `--workers`
  up if your OpenRouter rate limit allows.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from rules import (
    DEFAULT_PAIRWISE_PROMPT,
    LLM_RULES,
    LLM_RULES_NEED_HISTORY,
    regex_judge,
)

DEFAULT_WORKERS = 12
DEFAULT_JUDGE_MODEL = "openai/gpt-5.5"
DEFAULT_BASELINE_LABEL = "baseline"


def _format_history_window(history: list[dict], max_chars: int = 12000) -> str:
    """Render the last-N conversation history fitting into max_chars.

    History is windowed from the newest end and truncated by char budget.
    For very long threads where the relevant callback may be 100+ messages
    back, consider switching to a retrieval-augmented variant (FActScore /
    HalluSearch). See docs/methodology.md.
    """
    if not history:
        return "(no prior conversation)"
    lines: list[str] = []
    for msg in reversed(history):
        role = "USER" if msg.get("role") == "user" else "ASSISTANT"
        text = (msg.get("content") or "").strip()
        if not text:
            continue
        line = f"{role}: {text}"
        if sum(len(line_) for line_ in lines) + len(line) > max_chars:
            break
        lines.append(line)
    return "\n".join(reversed(lines))


def _judge_llm_rule(
    *,
    client,
    judge_model: str,
    rule_id: str,
    rule_prompt: str,
    user_text: str,
    response_bubbles: list[str],
    conversation_history: list[dict] | None = None,
) -> dict:
    response_text = "\n---\n".join(response_bubbles)
    history_block = ""
    if rule_id in LLM_RULES_NEED_HISTORY and conversation_history:
        history_block = (
            f"PRIOR CONVERSATION HISTORY (newest last):\n"
            f"{_format_history_window(conversation_history)}\n\n"
        )
    prompt = (
        f"{history_block}"
        f"USER MESSAGE:\n{user_text}\n\n"
        f"ASSISTANT REPLY (bubbles separated by ---):\n{response_text}\n\n"
        f"RULE:\n{rule_prompt}"
    )
    try:
        completion = client.chat.completions.create(
            model=judge_model,
            messages=[
                {
                    "role": "system",
                    "content": "You output ONLY a JSON object. No prose, no markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=200,
            temperature=0,
            response_format={"type": "json_object"},
        )
        content = completion.choices[0].message.content or "{}"
        parsed = json.loads(content)
        return {
            "violated": bool(parsed.get("violated")),
            "evidence": str(parsed.get("evidence", ""))[:200],
        }
    except Exception as exc:
        return {"violated": False, "evidence": f"judge_error: {type(exc).__name__}"}


def _judge_pairwise(
    *,
    client,
    judge_model: str,
    pairwise_prompt: str,
    user_text: str,
    response_a: list[str],
    response_b: list[str],
    conversation_history: list[dict] | None = None,
) -> dict:
    text_a = "\n---\n".join(response_a)
    text_b = "\n---\n".join(response_b)
    history_block = ""
    if conversation_history:
        history_block = (
            f"PRIOR CONVERSATION HISTORY (newest last):\n"
            f"{_format_history_window(conversation_history)}\n\n"
        )
    prompt = (
        f"{history_block}"
        f"USER MESSAGE:\n{user_text}\n\n"
        f"RESPONSE A:\n{text_a}\n\n"
        f"RESPONSE B:\n{text_b}\n\n"
        f"{pairwise_prompt}"
    )
    try:
        completion = client.chat.completions.create(
            model=judge_model,
            messages=[
                {
                    "role": "system",
                    "content": "You output ONLY a JSON object. No prose, no markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=200,
            temperature=0,
            response_format={"type": "json_object"},
        )
        content = completion.choices[0].message.content or "{}"
        parsed = json.loads(content)
        better = str(parsed.get("better", "tied")).upper()
        if better not in {"A", "B", "TIED"}:
            better = "TIED"
        return {
            "materially_different": bool(parsed.get("materially_different")),
            "better": better,
            "reason": str(parsed.get("reason", ""))[:200],
        }
    except Exception as exc:
        return {
            "materially_different": False,
            "better": "TIED",
            "reason": f"judge_error: {type(exc).__name__}",
        }


def _make_client():
    from openai import OpenAI

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY not set in env")
    return OpenAI(api_key=key, base_url="https://openrouter.ai/api/v1")


def _process_turn(
    *,
    client,
    judge_model: str,
    pairwise_prompt: str,
    workers: int,
    turn: dict,
    rng: random.Random,
    baseline_label: str,
) -> dict:
    """Per-turn: regex (sync) + LLM rules (parallel) + pairwise (parallel)."""
    user_text = turn["user_text"]
    baseline_bubbles = (turn.get("recorded_baseline") or {}).get("bubbles") or []
    history = turn.get("conversation_history") or []

    rows: list[dict] = [
        {"label": baseline_label, "bubbles": baseline_bubbles, "is_baseline": True}
    ]
    for cand in turn["candidates"]:
        rows.append(
            {
                "label": cand["label"],
                "bubbles": cand.get("bubbles") or [],
                "duration_ms": cand.get("duration_ms"),
                "error": cand.get("error"),
                "is_baseline": False,
            }
        )

    for row in rows:
        row["rules"] = regex_judge(
            "\n".join(row["bubbles"]), user_text, bubbles=row["bubbles"]
        )

    if not client:
        return {
            "turn_index": turn.get("turn_index"),
            "user_text": user_text,
            "conversation_history": history,
            "candidates": rows,
        }

    jobs: list[tuple] = []
    for row_idx, row in enumerate(rows):
        if not row["bubbles"]:
            continue
        for rule_id in LLM_RULES:
            jobs.append(("rule", row_idx, rule_id))
        if not row["is_baseline"] and baseline_bubbles:
            swap = rng.random() < 0.5
            jobs.append(("pw", row_idx, swap))

    def _run_job(job):
        kind = job[0]
        if kind == "rule":
            _, row_idx, rule_id = job
            row = rows[row_idx]
            res = _judge_llm_rule(
                client=client,
                judge_model=judge_model,
                rule_id=rule_id,
                rule_prompt=LLM_RULES[rule_id],
                user_text=user_text,
                response_bubbles=row["bubbles"],
                conversation_history=history,
            )
            return ("rule", row_idx, rule_id, res)
        _, row_idx, swap = job
        row = rows[row_idx]
        a, b = (
            (row["bubbles"], baseline_bubbles)
            if swap
            else (baseline_bubbles, row["bubbles"])
        )
        raw = _judge_pairwise(
            client=client,
            judge_model=judge_model,
            pairwise_prompt=pairwise_prompt,
            user_text=user_text,
            response_a=a,
            response_b=b,
            conversation_history=history,
        )
        if raw["better"] == "A":
            better_model = row["label"] if swap else baseline_label
        elif raw["better"] == "B":
            better_model = baseline_label if swap else row["label"]
        else:
            better_model = "tied"
        return (
            "pw",
            row_idx,
            {
                "candidate_was": "A" if swap else "B",
                "judge_pick": raw["better"],
                "better_model": better_model,
                "materially_different": raw["materially_different"],
                "reason": raw["reason"],
            },
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in as_completed(pool.submit(_run_job, j) for j in jobs):
            r = f.result()
            if r[0] == "rule":
                _, row_idx, rule_id, res = r
                rows[row_idx]["rules"][rule_id] = res
            else:
                _, row_idx, pw = r
                rows[row_idx]["pairwise_vs_baseline"] = pw

    return {
        "turn_index": turn.get("turn_index"),
        "user_text": user_text,
        "conversation_history": history,
        "candidates": rows,
    }


def _aggregate(judgements: list[dict]) -> dict[str, dict]:
    tally: dict[str, dict[str, dict[str, int]]] = {}
    for j in judgements:
        for cand in j["candidates"]:
            model = cand["label"]
            for rule, finding in (cand.get("rules") or {}).items():
                slot = tally.setdefault(model, {}).setdefault(
                    rule, {"violated": 0, "total": 0}
                )
                slot["total"] += 1
                if finding.get("violated"):
                    slot["violated"] += 1
    return tally


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--replays-dir",
        type=Path,
        default=Path("demo_data/replays"),
        help="dir of replay JSON files",
    )
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path("output/judgements"),
        help="where to write judgment JSONs",
    )
    ap.add_argument("--skip-llm", action="store_true", help="run only regex rules")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--seed", type=int, default=1337)
    ap.add_argument("--judge-model", type=str, default=DEFAULT_JUDGE_MODEL)
    ap.add_argument("--baseline-label", type=str, default=DEFAULT_BASELINE_LABEL)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    client = None if args.skip_llm else _make_client()

    judgements_per_thread: list[dict] = []
    replay_paths = sorted(args.replays_dir.glob("*.json"))
    if not replay_paths:
        raise SystemExit(f"no replay JSON found in {args.replays_dir}")

    for p in replay_paths:
        replay = json.loads(p.read_text())
        thread_uid = replay.get("uid", p.stem)
        judged_turns: list[dict] = [
            _process_turn(
                client=client,
                judge_model=args.judge_model,
                pairwise_prompt=DEFAULT_PAIRWISE_PROMPT,
                workers=args.workers,
                turn=t,
                rng=rng,
                baseline_label=args.baseline_label,
            )
            for t in replay["turns"]
        ]
        out = {"uid": thread_uid, "turns": judged_turns}
        (args.out_dir / f"{thread_uid}.json").write_text(
            json.dumps(out, indent=2, default=str)
        )
        judgements_per_thread.append({"uid": thread_uid, "candidates": judged_turns})
        print(f"judged {thread_uid}: {len(judged_turns)} turns")

    # Flat list for aggregation.
    flat: list[dict] = []
    for t in judgements_per_thread:
        for turn in t["candidates"]:
            flat.append({"candidates": turn["candidates"]})
    tally = _aggregate(flat)

    sample_findings = regex_judge("x", "y")
    rules_order = list(sample_findings.keys()) + (list(LLM_RULES) if client else [])
    models = sorted(tally.keys())

    print("\n=== rule violation rates (lower is better) ===")
    print(f"{'rule':28s}" + "".join(f"{m:18s}" for m in models))
    for rule in rules_order:
        row = f"{rule:28s}"
        for m in models:
            stat = tally.get(m, {}).get(rule)
            if stat and stat["total"]:
                pct = 100 * stat["violated"] / stat["total"]
                row += f"{stat['violated']}/{stat['total']} ({pct:.0f}%){'':6s}"[:18]
            else:
                row += f"{'-':18s}"
        print(row)

    print("\n=== per-model scalar averages ===")
    scalars: dict[str, dict] = {}
    for t in judgements_per_thread:
        for turn in t["candidates"]:
            for cand in turn["candidates"]:
                slot = scalars.setdefault(
                    cand["label"],
                    {"ratios": [], "ms": [], "bubbles": [], "chars": []},
                )
                lb = (cand.get("rules") or {}).get("length_ratio") or {}
                if lb.get("ratio"):
                    slot["ratios"].append(lb["ratio"])
                if lb.get("response_chars"):
                    slot["chars"].append(lb["response_chars"])
                if cand.get("duration_ms"):
                    slot["ms"].append(cand["duration_ms"])
                slot["bubbles"].append(len(cand.get("bubbles") or []))

    def _avg(xs):
        return f"{sum(xs) / len(xs):.1f}" if xs else "-"

    print(
        f"{'model':24s}  {'avg ratio':>10s}  {'avg chars':>10s}  "
        f"{'avg bubbles':>12s}  {'avg ms':>8s}"
    )
    for m, s in scalars.items():
        print(
            f"{m:24s}  {_avg(s['ratios']):>10s}  {_avg(s['chars']):>10s}  "
            f"{_avg(s['bubbles']):>12s}  {_avg(s['ms']):>8s}"
        )

    if client:
        print("\n=== pairwise vs baseline ===")
        pair_tally: dict[str, dict[str, int]] = {}
        for t in judgements_per_thread:
            for turn in t["candidates"]:
                for cand in turn["candidates"]:
                    pw = cand.get("pairwise_vs_baseline")
                    if not pw:
                        continue
                    slot = pair_tally.setdefault(
                        cand["label"],
                        {"diff": 0, "better": 0, "tied": 0, "worse": 0, "total": 0},
                    )
                    slot["total"] += 1
                    if pw["materially_different"]:
                        slot["diff"] += 1
                    if pw["better_model"] == cand["label"]:
                        slot["better"] += 1
                    elif pw["better_model"] == "tied":
                        slot["tied"] += 1
                    else:
                        slot["worse"] += 1
        for m, s in pair_tally.items():
            print(
                f"  {m:20s} different={s['diff']}/{s['total']}  "
                f"better={s['better']}  tied={s['tied']}  worse={s['worse']}"
            )


if __name__ == "__main__":
    main()
