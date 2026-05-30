"""Side-by-side iMessage-style HTML viewer for judged replays.

One HTML page per turn:
- Left: scrolling conversation history (last 40 messages), auto-scrolled to
  the current user message which is highlighted in yellow.
- Right: N columns (one per candidate model + baseline) with bubbles, rule
  violations, pairwise verdict tags, and a full rule grid.

Plus an `index.html` with all turns sorted by pairwise outcome:
- "flip"  = at least one candidate beat the baseline
- "draw"  = candidates all tied
- "hold"  = baseline won across the board

Filter checkboxes hide categories so you can read flips first.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

CSS = """
:root {
  --bg:#fff; --text:#000;
  --user:#007aff; --asst:#e5e5ea; --asst-text:#000; --meta:#8e8e93;
  --border:#e5e5ea; --hover:#f7f7f8; --highlight:#fff7c2;
  --col-bg:#fafafa;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg:#000; --text:#fff;
    --asst:#26252a; --asst-text:#fff; --meta:#8e8e93;
    --border:#2c2c2e; --hover:#1c1c1e; --highlight:#3a3216;
    --col-bg:#1a1a1c;
  }
}
* { box-sizing: border-box; }
body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",sans-serif;
  font-size:14px; background:var(--bg); color:var(--text);
  display:grid; grid-template-columns: 420px 1fr; min-height:100vh; }
.history { padding:60px 12px 80px; overflow-y:auto; max-height:100vh;
  border-right:1px solid var(--border); }
.bubble-row { display:flex; margin:2px 0; }
.bubble-row.user { justify-content:flex-end; }
.bubble-row.assistant { justify-content:flex-start; }
.bubble { max-width:78%; padding:7px 12px; border-radius:16px; line-height:1.35;
  white-space:pre-wrap; word-wrap:break-word; font-size:13px; }
.bubble.user { background:var(--user); color:#fff; border-bottom-right-radius:4px; }
.bubble.assistant { background:var(--asst); color:var(--asst-text); border-bottom-left-radius:4px; }
.bubble.highlight { outline:3px solid var(--highlight); outline-offset:2px; }
.right { display:flex; flex-direction:column; padding:0; overflow-y:auto;
  max-height:100vh; }
header { position:sticky; top:0; background:var(--bg); z-index:5;
  padding:12px 16px; border-bottom:1px solid var(--border); }
header h2 { margin:0; font-size:14px; }
header .nav { font-size:12px; color:var(--meta); margin-top:4px; }
header .nav a { color:var(--user); text-decoration:none; }
.cols { display:grid; grid-template-columns: repeat(var(--cols, 4), minmax(220px, 1fr));
  gap:1px; background:var(--border); flex:1; overflow-x:auto; }
.col { background:var(--col-bg); padding:14px 12px; overflow-y:auto; }
.col h3 { margin:0 0 8px; font-size:12px; font-weight:600;
  font-family:ui-monospace,Menlo,monospace; }
.col .resp-bubble { background:var(--asst); padding:7px 12px;
  border-radius:14px; margin:4px 0; font-size:13px; white-space:pre-wrap; }
.col.is-baseline h3 { color:#1f6b1f; }
.col.is-cand h3 { color:#5a1f8b; }
.col .pw {
  margin-top:10px; padding:6px 10px; border-radius:6px; font-size:11px;
  background:var(--hover); color:var(--text);
}
.col .pw.better { background:#d6f5d6; color:#1f6b1f; }
.col .pw.worse  { background:#ffd6d6; color:#8b1f1f; }
.col .pw.tied   { background:#fff3d6; color:#8b6b1f; }
@media (prefers-color-scheme: dark) {
  .col .pw.better { background:#1e3a1e; color:#a3d6a3; }
  .col .pw.worse  { background:#3a1e1e; color:#ff8888; }
  .col .pw.tied   { background:#3a2f1e; color:#d6b97a; }
}
.violations { margin-top:8px; font-size:11px; color:var(--meta);
  font-family:ui-monospace,Menlo,monospace; line-height:1.4; }
.violations .v { display:inline-block; background:#ffd6d6; color:#8b1f1f;
  padding:1px 6px; border-radius:8px; margin:1px 2px 1px 0; }
@media (prefers-color-scheme: dark) { .violations .v { background:#3a1e1e; color:#ff8888; } }
.rules-grid { margin-top:10px; font-size:10px; line-height:1.35;
  font-family:ui-monospace,Menlo,monospace; color:var(--meta); }
.rules-grid .pass { color:var(--meta); opacity:0.55; }
.rules-grid .fail { color:#c0392b; font-weight:600; }
@media (prefers-color-scheme: dark) { .rules-grid .fail { color:#ff8888; } }
.rules-grid .ev { color:var(--meta); opacity:0.7; font-style:italic; }
.duration { margin-top:6px; font-size:10px; color:var(--meta);
  font-family:ui-monospace,Menlo,monospace; }
.baseline-tag { margin-top:10px; padding:6px 10px; border-radius:6px; font-size:11px;
  background:var(--hover); color:var(--meta); border:1px dashed var(--border); }
.index-list { padding:30px; max-width:1100px; margin:0 auto; }
.index-list a { display:block; padding:10px 12px; border:1px solid var(--border);
  border-radius:8px; margin:6px 0; text-decoration:none; color:var(--text); font-size:13px; }
.index-list a:hover { background:var(--hover); }
.pill { display:inline-block; font-size:10px; padding:1px 7px; border-radius:99px;
  margin-left:4px; }
.pill.flip { background:#d6f5d6; color:#1f6b1f; }
.pill.draw { background:#fff3d6; color:#8b6b1f; }
.pill.hold { background:#ffd6d6; color:#8b1f1f; }
@media (prefers-color-scheme: dark) {
  .pill.flip { background:#1e3a1e; color:#a3d6a3; }
  .pill.draw { background:#3a2f1e; color:#d6b97a; }
  .pill.hold { background:#3a1e1e; color:#ff8888; }
}
.filter-bar { background:var(--bg); padding:14px; border-bottom:1px solid var(--border);
  font-size:13px; }
.filter-bar label { margin-right:14px; cursor:pointer; }
"""


def _esc(s) -> str:
    return html.escape(str(s) if s is not None else "")


def _render_history(history: list[dict], current_user_text: str) -> str:
    out: list[str] = ['<div class="history" id="history">']
    tail = history[-40:]
    for msg in tail:
        role = "user" if msg.get("role") == "user" else "assistant"
        text = (msg.get("content") or "").strip()
        if not text:
            continue
        cls = f"bubble {role}"
        out.append(
            f'<div class="bubble-row {role}"><div class="{cls}">{_esc(text)}</div></div>'
        )
    out.append(
        '<div class="bubble-row user">'
        f'<div class="bubble user highlight" id="current-user-msg">{_esc(current_user_text)}</div>'
        "</div>"
    )
    out.append("</div>")
    return "\n".join(out)


def _render_column(cand: dict, baseline_label: str) -> str:
    label = cand["label"]
    bubbles = cand.get("bubbles") or []
    rules = cand.get("rules") or {}
    pairwise = cand.get("pairwise_vs_baseline")
    is_baseline = label == baseline_label
    cls = "col is-baseline" if is_baseline else "col is-cand"

    bubble_html = "".join(
        f'<div class="resp-bubble">{_esc(b)}</div>' for b in bubbles
    ) or '<div class="resp-bubble" style="opacity:0.5">(no response)</div>'

    violations = [r for r, f in rules.items() if f.get("violated")]
    violations_html = ""
    if violations:
        violations_html = (
            '<div class="violations">'
            + "".join(f'<span class="v">{_esc(r)}</span>' for r in violations)
            + "</div>"
        )

    rules_grid_rows: list[str] = []
    if rules:
        for rule_name, finding in rules.items():
            violated = finding.get("violated")
            cls_rule = "fail" if violated else "pass"
            mark = "✗" if violated else "✓"
            evidence = finding.get("evidence", "")
            ev_html = (
                f' <span class="ev">{_esc(evidence)[:60]}</span>'
                if violated and evidence
                else ""
            )
            rules_grid_rows.append(
                f'<div class="{cls_rule}">{mark} {_esc(rule_name)}{ev_html}</div>'
            )
    violated_count = sum(1 for r in rules.values() if r.get("violated"))
    rules_grid_html = ""
    if rules_grid_rows:
        rules_grid_html = (
            f'<div class="rules-grid"><div style="margin-bottom:4px;'
            f'font-weight:600;">{violated_count}/{len(rules)} rules violated</div>'
            f'{"".join(rules_grid_rows)}</div>'
        )

    pw_html = ""
    if is_baseline:
        pw_html = (
            '<div class="baseline-tag">baseline (no pairwise self-comparison)</div>'
        )
    elif pairwise:
        outcome = (
            "better"
            if pairwise.get("better_model") == label
            else "worse"
            if pairwise.get("better_model") not in (label, "tied")
            else "tied"
        )
        diff = "diff" if pairwise.get("materially_different") else "same"
        pw_html = (
            f'<div class="pw {outcome}">'
            f"<b>vs baseline:</b> {_esc(outcome)} ({_esc(diff)}) {_esc('— ' + (pairwise.get('reason') or ''))[:200]}"
            "</div>"
        )

    duration_html = ""
    if not is_baseline and cand.get("duration_ms"):
        duration_html = f'<div class="duration">latency: {cand["duration_ms"]}ms</div>'

    return (
        f'<div class="{cls}">'
        f"<h3>{_esc(label)}</h3>"
        f"{bubble_html}"
        f"{duration_html}"
        f"{violations_html}"
        f"{pw_html}"
        f"{rules_grid_html}"
        "</div>"
    )


def _classify_turn(turn: dict, baseline_label: str) -> str:
    outcomes: list[str] = []
    for c in turn["candidates"]:
        if c["label"] == baseline_label:
            continue
        pw = c.get("pairwise_vs_baseline") or {}
        bm = pw.get("better_model")
        if bm == c["label"]:
            outcomes.append("flip")
        elif bm == "tied":
            outcomes.append("draw")
        elif bm == baseline_label:
            outcomes.append("hold")
    if "flip" in outcomes:
        return "flip"
    if any(o == "hold" for o in outcomes):
        return "hold"
    return "draw"


def _render_turn_page(
    judgement: dict,
    turn: dict,
    baseline_label: str,
    candidate_order: list[str],
    prev_uid: str | None,
    next_uid: str | None,
) -> str:
    uid = judgement["uid"]
    turn_idx = turn.get("turn_index")
    user_text = turn["user_text"]
    history = turn.get("conversation_history") or []
    cands_by_label = {c["label"]: c for c in turn["candidates"]}

    history_html = _render_history(history, user_text)

    visible_cols = [lab for lab in candidate_order if lab in cands_by_label]
    # Any candidates not in candidate_order get appended at the end so
    # nothing silently disappears.
    for lab in cands_by_label:
        if lab not in visible_cols:
            visible_cols.append(lab)
    cols_html = "".join(_render_column(cands_by_label[lab], baseline_label) for lab in visible_cols)
    cols_style = f"style='--cols:{len(visible_cols)}'"

    nav = []
    if prev_uid:
        nav.append(f'<a href="{prev_uid}">← prev</a>')
    nav.append('<a href="index.html">all turns</a>')
    if next_uid:
        nav.append(f'<a href="{next_uid}">next →</a>')

    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<title>{_esc(uid)} turn {turn_idx}</title>
<style>{CSS}</style></head>
<body>
{history_html}
<div class="right">
  <header>
    <h2>{_esc(uid)} · turn {turn_idx}</h2>
    <div class="nav">{' · '.join(nav)}</div>
  </header>
  <div class="cols" {cols_style}>{cols_html}</div>
</div>
<script>
window.addEventListener('load', () => {{
  const h = document.getElementById('history');
  if (h) h.scrollTop = h.scrollHeight;
}});
</script>
</body></html>
"""


def _render_index(items: list[dict]) -> str:
    counts = {"flip": 0, "draw": 0, "hold": 0}
    for it in items:
        counts[it["classification"]] = counts.get(it["classification"], 0) + 1

    rows: list[str] = []
    order = {"flip": 0, "draw": 1, "hold": 2}
    items_sorted = sorted(
        items, key=lambda x: (order.get(x["classification"], 9), x["uid"], x["turn_idx"])
    )
    for it in items_sorted:
        pill = it["classification"]
        rows.append(
            f'<a href="{_esc(it["file"])}" data-class="{_esc(it["classification"])}">'
            f'<b>{_esc(it["uid"][:8])}</b> turn {it["turn_idx"]} '
            f'<span class="pill {pill}">{_esc(it["classification"])}</span><br>'
            f'<span style="color:var(--meta)">{_esc(it["user_text"][:200])}</span>'
            "</a>"
        )

    filter_html = (
        '<div class="filter-bar">'
        "<b>Show:</b> "
        '<label><input type="checkbox" class="ft" value="flip" checked> flips (candidate beat baseline)</label>'
        '<label><input type="checkbox" class="ft" value="draw" checked> draws</label>'
        '<label><input type="checkbox" class="ft" value="hold" checked> holds (baseline won)</label>'
        "</div>"
    )

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>replay eval</title>
<style>{CSS} body {{ display:block; }}</style></head>
<body>
{filter_html}
<div class="index-list">
  <h2>Replay turns: {len(items)} total
    · <span class="pill flip">flip {counts.get('flip',0)}</span>
    · <span class="pill draw">draw {counts.get('draw',0)}</span>
    · <span class="pill hold">hold {counts.get('hold',0)}</span>
  </h2>
  {''.join(rows)}
</div>
<script>
function apply() {{
  const want = new Set([...document.querySelectorAll('.ft:checked')].map(e => e.value));
  document.querySelectorAll('.index-list a').forEach(a => {{
    a.style.display = want.has(a.dataset.class) ? '' : 'none';
  }});
}}
document.querySelectorAll('.ft').forEach(el => el.addEventListener('change', apply));
apply();
</script>
</body></html>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--judgements-dir", type=Path, default=Path("output/judgements")
    )
    ap.add_argument("--out-dir", type=Path, default=Path("output/replays_html"))
    ap.add_argument(
        "--baseline-label", type=str, default="baseline",
        help="label of the recorded baseline in the candidates list"
    )
    ap.add_argument(
        "--candidate-order",
        type=str,
        default=None,
        help="comma-separated label order for columns (e.g. 'cand-a,cand-b,baseline'); "
        "labels not listed get appended at the end",
    )
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    candidate_order = (
        [s.strip() for s in args.candidate_order.split(",") if s.strip()]
        if args.candidate_order
        else []
    )

    judgement_files = sorted(args.judgements_dir.glob("*.json"))
    if not judgement_files:
        raise SystemExit(f"no judgement files in {args.judgements_dir}")

    flat: list[tuple[dict, dict, str]] = []
    for p in judgement_files:
        j = json.loads(p.read_text())
        for turn in j["turns"]:
            fname = f"{j['uid']}__t{turn.get('turn_index')}.html"
            flat.append((j, turn, fname))

    for i, (j, turn, fname) in enumerate(flat):
        prev_uid = flat[i - 1][2] if i > 0 else None
        next_uid = flat[i + 1][2] if i + 1 < len(flat) else None
        page = _render_turn_page(
            j, turn, args.baseline_label, candidate_order, prev_uid, next_uid
        )
        (args.out_dir / fname).write_text(page)

    index_items: list[dict] = []
    for j, turn, fname in flat:
        index_items.append(
            {
                "file": fname,
                "uid": j["uid"],
                "turn_idx": turn.get("turn_index"),
                "classification": _classify_turn(turn, args.baseline_label),
                "user_text": turn["user_text"],
            }
        )
    (args.out_dir / "index.html").write_text(_render_index(index_items))
    print(f"rendered {len(flat)} turn pages → {args.out_dir}")


if __name__ == "__main__":
    main()
