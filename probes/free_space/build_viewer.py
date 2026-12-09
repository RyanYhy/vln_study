"""Build a local HTML viewer for a free_space probe run."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Dict, List

PROBE_DIR = Path(__file__).resolve().parent
VARIANTS = ("rgb", "rgb_text", "rgb_map", "rgb_depth", "rgb_map_text")


def _load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def collect(run_dir: Path) -> Dict[str, Any]:
    run_dir = Path(run_dir)
    summary = _load_json(run_dir / "summary.json")
    meta = _load_json(run_dir / "meta.json") if (run_dir / "meta.json").exists() else {}
    rows = list(csv.DictReader(open(run_dir / "scores.csv", encoding="utf-8")))

    by_step: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        sid = r["step_id"]
        step = by_step.setdefault(sid, {"step_id": sid, "variants": {}})
        step["gt_forward_ok"] = r["gt_forward_ok"] == "True"
        step["gt_open_angles"] = json.loads(r["gt_open_angles"])
        step["depth_forward_ok"] = r["depth_forward_ok"] == "True"
        step["depth_free_ahead_m"] = float(r["depth_free_ahead_m"])
        step["variants"][r["variant"]] = {
            "forward_correct": r["forward_correct"] == "True",
            "false_free": r["false_free"] == "True",
            "false_blocked": r["false_blocked"] == "True",
            "open_precision": None if r["open_precision"] in ("", "None") else float(r["open_precision"]),
            "open_recall": None if r["open_recall"] in ("", "None") else float(r["open_recall"]),
            "parse_fail": r["parse_fail"] == "True",
            "pred_forward": r["pred_forward"] or None,
            "pred_opens": json.loads(r["pred_opens"]) if r["pred_opens"] else [],
        }

    steps_out: List[Dict[str, Any]] = []
    for step_dir in sorted((run_dir / "steps").iterdir()):
        if not step_dir.is_dir():
            continue
        sid = step_dir.name
        base = by_step.get(sid, {"step_id": sid, "variants": {}})
        truth = _load_json(step_dir / "truth.json")
        meta_step = _load_json(step_dir / "meta_step.json") if (step_dir / "meta_step.json").exists() else {}
        summary_text = ""
        st = step_dir / "summary_text.txt"
        if st.exists():
            summary_text = st.read_text(encoding="utf-8").strip()

        variants_detail = {}
        for v in VARIANTS:
            vdir = step_dir / f"variant_{v}"
            if not vdir.exists():
                continue
            resp = _load_json(vdir / "response.json") if (vdir / "response.json").exists() else {}
            req = _load_json(vdir / "request.json") if (vdir / "request.json").exists() else {}
            images = sorted(p.name for p in vdir.glob("image_*.png"))
            scored = base.get("variants", {}).get(v, {})
            variants_detail[v] = {
                **scored,
                "response_text": resp.get("text") or "",
                "error": resp.get("error"),
                "question": req.get("question") or "",
                "grid_meta": req.get("grid_meta"),
                "images": [f"steps/{sid}/variant_{v}/{name}" for name in images],
            }

        steps_out.append({
            "step_id": sid,
            "episode": meta_step.get("episode"),
            "scene": meta_step.get("scene"),
            "step": meta_step.get("step"),
            "pick_reason": meta_step.get("pick_reason"),
            "rgb_mae": meta_step.get("rgb_mae"),
            "truth": truth,
            "summary_text": summary_text,
            "gt_forward_ok": base.get("gt_forward_ok", truth.get("forward_ok_0_5m")),
            "gt_open_angles": base.get("gt_open_angles", truth.get("open_angles")),
            "depth_forward_ok": base.get("depth_forward_ok"),
            "depth_free_ahead_m": base.get("depth_free_ahead_m"),
            "rgb": f"steps/{sid}/rgb.png",
            "map": f"steps/{sid}/map.png",
            "depth_color": f"steps/{sid}/depth_color.png",
            "variants": variants_detail,
            "any_false_free": any(variants_detail.get(v, {}).get("false_free") for v in VARIANTS),
            "any_wrong": any(
                not variants_detail.get(v, {}).get("forward_correct", True) for v in VARIANTS
            ),
        })

    return {
        "run_id": run_dir.name,
        "meta": meta,
        "summary": summary,
        "variants": list(VARIANTS),
        "steps": steps_out,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>free_space probe · __RUN_ID__</title>
<style>
:root {
  --bg: #f4f1ea;
  --paper: #fffcf7;
  --ink: #1f2a24;
  --muted: #5c6b63;
  --line: #d5d0c4;
  --ok: #2f6f4e;
  --bad: #a33b2b;
  --warn: #9a6b16;
  --accent: #2c5f6e;
  --chip: #e8e2d6;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font: 14px/1.45 "IBM Plex Sans", "Noto Sans SC", sans-serif;
  color: var(--ink);
  background:
    radial-gradient(1200px 600px at 10% -10%, #e7efe8 0%, transparent 60%),
    radial-gradient(900px 500px at 100% 0%, #e4ecef 0%, transparent 55%),
    var(--bg);
}
header {
  padding: 18px 22px 10px;
  border-bottom: 1px solid var(--line);
  background: rgba(255,252,247,0.92);
  backdrop-filter: blur(6px);
  position: sticky; top: 0; z-index: 5;
}
header h1 {
  margin: 0 0 4px;
  font: 600 20px/1.2 "IBM Plex Serif", "Noto Serif SC", serif;
  letter-spacing: -0.02em;
}
header .sub { color: var(--muted); font-size: 13px; }
.summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px;
  margin-top: 12px;
}
.card {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 10px 12px;
}
.card .name { font-weight: 600; margin-bottom: 4px; }
.card .metric { color: var(--muted); font-size: 12px; }
.card .metric b { color: var(--ink); font-weight: 600; }
.layout {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 0;
  min-height: calc(100vh - 160px);
}
.sidebar {
  border-right: 1px solid var(--line);
  background: rgba(255,252,247,0.7);
  padding: 12px;
  overflow: auto;
  max-height: calc(100vh - 160px);
  position: sticky; top: 160px;
}
.filters { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.filters button, .variants button {
  border: 1px solid var(--line);
  background: var(--chip);
  color: var(--ink);
  border-radius: 999px;
  padding: 4px 10px;
  cursor: pointer;
  font-size: 12px;
}
.filters button.active, .variants button.active {
  background: var(--accent);
  border-color: var(--accent);
  color: white;
}
.step-list { list-style: none; margin: 0; padding: 0; }
.step-list li {
  padding: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
  border: 1px solid transparent;
  margin-bottom: 4px;
}
.step-list li:hover { background: #efe9dc; }
.step-list li.active { background: #e3eef1; border-color: #b7ced4; }
.step-list .sid { font-weight: 600; font-size: 12px; }
.step-list .meta { color: var(--muted); font-size: 11px; margin-top: 2px; }
.badge {
  display: inline-block;
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 999px;
  margin-right: 4px;
}
.badge.ok { background: #d7ebe0; color: var(--ok); }
.badge.bad { background: #f3d9d4; color: var(--bad); }
.badge.warn { background: #f3e4c3; color: var(--warn); }
.main { padding: 16px 20px 40px; }
.images {
  display: grid;
  grid-template-columns: 1.4fr 0.7fr 1.1fr;
  gap: 10px;
  margin: 12px 0;
}
.images figure {
  margin: 0;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
}
.images figcaption {
  padding: 6px 10px;
  font-size: 12px;
  color: var(--muted);
  border-bottom: 1px solid var(--line);
}
.images img { display: block; width: 100%; background: #111; }
.truth-box, .text-box, .resp-box {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 12px 14px;
  margin: 10px 0;
}
.truth-box code, .text-box code { font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 12px; }
.variants { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0 8px; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.sent-imgs { display: flex; gap: 8px; flex-wrap: wrap; }
.sent-imgs img {
  max-height: 220px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: #111;
}
pre {
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
  font: 12px/1.45 "IBM Plex Mono", ui-monospace, monospace;
}
.hidden { display: none !important; }
@media (max-width: 980px) {
  .layout { grid-template-columns: 1fr; }
  .sidebar { position: static; max-height: none; }
  .images { grid-template-columns: 1fr; }
  .grid2 { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<header>
  <h1>free_space probe · __RUN_ID__</h1>
  <div class="sub">离线判断诊断 · 点左侧 step 看 RGB / 小图 / 深度 / 五种模型回答</div>
  <div class="summary" id="summary"></div>
</header>
<div class="layout">
  <aside class="sidebar">
    <div class="filters" id="filters">
      <button data-filter="all" class="active">全部</button>
      <button data-filter="wrong">前进判错</button>
      <button data-filter="false_free">误判能走</button>
      <button data-filter="blocked">truth 堵住</button>
      <button data-filter="free">truth 能走</button>
    </div>
    <ul class="step-list" id="stepList"></ul>
  </aside>
  <main class="main" id="main">
    <p class="sub">加载中…</p>
  </main>
</div>
<script>
const DATA = __DATA_JSON__;

function pct(x) {
  if (x === null || x === undefined) return "—";
  return (100 * x).toFixed(0) + "%";
}
function yn(ok) {
  return ok
    ? '<span class="badge ok">free</span>'
    : '<span class="badge bad">blocked</span>';
}
function mark(ok) {
  return ok
    ? '<span class="badge ok">对</span>'
    : '<span class="badge bad">错</span>';
}

function renderSummary() {
  const el = document.getElementById("summary");
  const s = DATA.summary;
  const depth = s.depth_forward_agree_rate;
  let html = `<div class="card"><div class="name">总览</div>
    <div class="metric">steps <b>${s.n_steps}</b></div>
    <div class="metric">深度投影一致率 <b>${pct(depth)}</b></div></div>`;
  for (const v of DATA.variants) {
    const m = s.variants[v];
    html += `<div class="card"><div class="name">${v}</div>
      <div class="metric">前进 <b>${pct(m.forward_accuracy)}</b></div>
      <div class="metric">误判能走 <b>${pct(m.false_free_rate)}</b></div>
      <div class="metric">开口召回 <b>${pct(m.open_recall)}</b></div></div>`;
  }
  el.innerHTML = html;
}

let filter = "all";
let activeId = null;
let activeVariant = "rgb_depth";

function stepVisible(step) {
  if (filter === "all") return true;
  if (filter === "wrong") return step.any_wrong;
  if (filter === "false_free") return step.any_false_free;
  if (filter === "blocked") return !step.gt_forward_ok;
  if (filter === "free") return step.gt_forward_ok;
  return true;
}

function renderList() {
  const ul = document.getElementById("stepList");
  ul.innerHTML = "";
  const visible = DATA.steps.filter(stepVisible);
  for (const step of visible) {
    const li = document.createElement("li");
    li.dataset.id = step.step_id;
    if (step.step_id === activeId) li.classList.add("active");
    const tags = [];
    tags.push(step.gt_forward_ok ? '<span class="badge ok">通</span>' : '<span class="badge bad">堵</span>');
    if (step.any_false_free) tags.push('<span class="badge warn">误走</span>');
    if (step.depth_forward_ok !== step.gt_forward_ok) tags.push('<span class="badge warn">投影≠</span>');
    li.innerHTML = `<div class="sid">ep${step.episode} · step ${String(step.step).padStart(2,"0")}</div>
      <div class="meta">${tags.join("")} depth ${step.depth_free_ahead_m} m · truth ${step.truth.forward_free_m} m</div>`;
    li.onclick = () => selectStep(step.step_id);
    ul.appendChild(li);
  }
  if (!visible.find(s => s.step_id === activeId)) {
    activeId = visible.length ? visible[0].step_id : null;
  }
  if (activeId) selectStep(activeId);
  else document.getElementById("main").innerHTML = "<p class=\"sub\">没有匹配的 step</p>";
}

function selectStep(id) {
  activeId = id;
  for (const li of document.querySelectorAll(".step-list li")) {
    li.classList.toggle("active", li.dataset.id === id);
  }
  const step = DATA.steps.find(s => s.step_id === id);
  if (!step) return;
  renderMain(step);
}

function renderMain(step) {
  const main = document.getElementById("main");
  const v = step.variants[activeVariant] || step.variants[DATA.variants[0]];
  if (!step.variants[activeVariant]) activeVariant = DATA.variants.find(x => step.variants[x]) || "rgb";

  const variantBtns = DATA.variants.map(name => {
    const sc = step.variants[name];
    if (!sc) return "";
    const cls = name === activeVariant ? "active" : "";
    const tag = sc.false_free ? "误走" : (sc.forward_correct ? "对" : "错");
    return `<button class="${cls}" data-v="${name}">${name} · ${tag}</button>`;
  }).join("");

  const sc = step.variants[activeVariant];
  main.innerHTML = `
    <h2 style="margin:0 0 4px;font:600 18px/1.2 'IBM Plex Serif',serif">
      ep${step.episode} step ${step.step}
      ${yn(step.gt_forward_ok)}
      ${step.depth_forward_ok === step.gt_forward_ok ? "" : '<span class="badge warn">深度投影不一致</span>'}
    </h2>
    <div class="sub">${step.step_id}${step.pick_reason ? " · " + step.pick_reason : ""}</div>

    <div class="images">
      <figure><figcaption>RGB（重渲染）</figcaption><img src="${step.rgb}" alt="rgb"/></figure>
      <figure><figcaption>可通行小图</figcaption><img src="${step.map}" alt="map"/></figure>
      <figure><figcaption>上色深度</figcaption><img src="${step.depth_color}" alt="depth"/></figure>
    </div>

    <div class="grid2">
      <div class="truth-box">
        <b>Truth（navmesh）</b><br/>
        forward_free_m = <code>${step.truth.forward_free_m}</code>
        · forward_ok = <code>${step.truth.forward_ok_0_5m}</code><br/>
        open_angles = <code>${JSON.stringify(step.truth.open_angles)}</code><br/>
        depth free_ahead = <code>${step.depth_free_ahead_m}</code> m
        · depth_ok = <code>${step.depth_forward_ok}</code>
      </div>
      <div class="text-box">
        <b>summary_text</b>
        <pre>${step.summary_text || "—"}</pre>
      </div>
    </div>

    <div class="variants" id="variantBar">${variantBtns}</div>

    <div class="resp-box">
      <div style="margin-bottom:8px">
        预测 ${sc.pred_forward ? yn(sc.pred_forward === "free") : '<span class="badge warn">解析失败</span>'}
        ${mark(sc.forward_correct)}
        ${sc.false_free ? '<span class="badge warn">误判能走</span>' : ""}
        ${sc.false_blocked ? '<span class="badge warn">误判堵住</span>' : ""}
        · opens <code>${JSON.stringify(sc.pred_opens || [])}</code>
        · P/R ${sc.open_precision == null ? "—" : sc.open_precision.toFixed(2)} / ${sc.open_recall == null ? "—" : sc.open_recall.toFixed(2)}
      </div>
      <div class="sent-imgs">
        ${(sc.images || []).map((src,i) => `<img src="${src}" alt="image ${i+1}" title="image ${i+1}"/>`).join("")}
      </div>
      <div style="margin-top:10px"><b>模型回复</b></div>
      <pre>${(sc.response_text || sc.error || "—").replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]))}</pre>
    </div>
  `;

  for (const btn of document.querySelectorAll("#variantBar button")) {
    btn.onclick = () => {
      activeVariant = btn.dataset.v;
      renderMain(step);
    };
  }
}

document.getElementById("filters").onclick = (e) => {
  const btn = e.target.closest("button[data-filter]");
  if (!btn) return;
  filter = btn.dataset.filter;
  for (const b of document.querySelectorAll("#filters button")) b.classList.toggle("active", b === btn);
  renderList();
};

renderSummary();
renderList();
</script>
</body>
</html>
"""


def build(run_dir: Path) -> Path:
    run_dir = Path(run_dir)
    data = collect(run_dir)
    html = (
        HTML_TEMPLATE
        .replace("__RUN_ID__", data["run_id"])
        .replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False))
    )
    out = run_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    # also dump data.json for debugging / reuse
    (run_dir / "viewer_data.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "run_dir",
        type=Path,
        nargs="?",
        default=PROBE_DIR / "results" / "2026-11-16_2014_offline1",
    )
    args = ap.parse_args()
    out = build(args.run_dir)
    print(out)


if __name__ == "__main__":
    main()
