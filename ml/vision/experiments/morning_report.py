"""Generate a single markdown + HTML morning report.

Run this after `src.overnight` finishes. Aggregates every JSON/CSV in outputs/
into a single `outputs/MORNING_REPORT.md` with a verdict line + file checklist.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

OUT = Path("outputs/MORNING_REPORT.md")


def _load_json(p: Path):
    if not p.exists(): return None
    try: return json.loads(p.read_text())
    except Exception: return None


def _fmt_f(v, digits=3):
    try: return f"{v:.{digits}f}"
    except Exception: return "?"


def main() -> None:
    lines: list[str] = []
    out_dir = Path("outputs")

    lines.append(f"# Morning report  ({time.strftime('%Y-%m-%d %H:%M')})\n")

    # ----- Overnight log tail ---------------------------------------------
    log_path = out_dir / "overnight.log"
    if log_path.exists():
        lines.append("## Overnight log — final 40 lines\n")
        lines.append("```")
        lines.append("\n".join(log_path.read_text().splitlines()[-40:]))
        lines.append("```\n")

    # ----- Models comparison ---------------------------------------------
    gbm_mvp = _load_json(out_dir / "baseline_gbm_metrics.json")
    gbm_full = _load_json(out_dir / "baseline_gbm_full_metrics.json")
    cnn_mvp = _load_json(out_dir / "baseline_cnn_metrics.json")
    cnn_full = _load_json(out_dir / "baseline_cnn_full_metrics.json")

    lines.append("## Model comparison\n")
    lines.append("| Model | Train set | Holdout | ROC-AUC | PR-AUC | F1@0.5 |")
    lines.append("|---|---|---|---|---|---|")
    if gbm_mvp:
        lines.append(f"| GBM (MVP) | UKR1+UKR2 | UKR6 | "
                     f"{_fmt_f(gbm_mvp.get('roc_auc'))} | {_fmt_f(gbm_mvp.get('pr_auc'))} | "
                     f"{_fmt_f(gbm_mvp.get('f1@0.5'))} |")
    if cnn_mvp:
        lines.append(f"| CNN Siamese (MVP) | UKR1+UKR2 | UKR6 | "
                     f"{_fmt_f(cnn_mvp.get('roc_auc'))} | {_fmt_f(cnn_mvp.get('pr_auc'))} | "
                     f"{_fmt_f(cnn_mvp.get('f1@0.5'))} |")
    if gbm_full:
        o = gbm_full.get("overall_holdout", {})
        lines.append(f"| GBM (full-18) | all − holdout | UKR5/6/7/17 | "
                     f"{_fmt_f(o.get('roc_auc'))} | {_fmt_f(o.get('pr_auc'))} | - |")
    if cnn_full:
        lines.append(f"| CNN Siamese (full-18) | all − holdout | UKR5/6/7/17 | "
                     f"{_fmt_f(cnn_full.get('roc_auc'))} | {_fmt_f(cnn_full.get('pr_auc'))} | "
                     f"{_fmt_f(cnn_full.get('f1@0.5'))} |")
    lines.append("")

    # Per-AOI holdout metrics for full-dataset models
    if gbm_full and gbm_full.get("per_aoi"):
        lines.append("### Per-holdout-AOI (GBM full)\n")
        lines.append("| AOI | n | n_pos | ROC-AUC | PR-AUC | F1@0.5 |")
        lines.append("|---|---|---|---|---|---|")
        for aoi, m in gbm_full["per_aoi"].items():
            lines.append(f"| {aoi} | {m['n']} | {m['n_pos']} | "
                         f"{_fmt_f(m['roc_auc'])} | {_fmt_f(m['pr_auc'])} | "
                         f"{_fmt_f(m.get('f1@0.5'))} |")
        lines.append("")

    if cnn_full and cnn_full.get("per_aoi"):
        lines.append("### Per-holdout-AOI (CNN full)\n")
        lines.append("| AOI | n | n_pos | ROC-AUC | PR-AUC |")
        lines.append("|---|---|---|---|---|")
        for aoi, m in cnn_full["per_aoi"].items():
            lines.append(f"| {aoi} | {m['n']} | {m['n_pos']} | "
                         f"{_fmt_f(m['roc_auc'])} | {_fmt_f(m['pr_auc'])} |")
        lines.append("")

    # ----- Feature ablation ----------------------------------------------
    abl = _load_json(out_dir / "feature_ablation.json")
    if abl and abl.get("groups"):
        lines.append("## Feature ablation (GBM)\n")
        lines.append("| Subset | # features | ROC-AUC | PR-AUC |")
        lines.append("|---|---|---|---|")
        for g, m in abl["groups"].items():
            lines.append(f"| {g} | {m['n_features']} | "
                         f"{_fmt_f(m['holdout_roc_auc'])} | {_fmt_f(m['holdout_pr_auc'])} |")
        lines.append("")

    # ----- Kremenchuk ----------------------------------------------------
    kre = _load_json(out_dir / "kremenchuk_metrics.json")
    if kre:
        lines.append("## Kremenchuk zero-shot (UKR17, industrial strike 2022-06-27)\n")
        lines.append(f"- n = {kre.get('n')}  positives = {kre.get('n_pos')}")
        lines.append(f"- ROC-AUC = {_fmt_f(kre.get('roc_auc'))}")
        lines.append(f"- PR-AUC  = {_fmt_f(kre.get('pr_auc'))}")
        lines.append(f"- Model: `{kre.get('model')}`")
        lines.append("")

    # ----- Mukachevo deltas ---------------------------------------------
    # Prefer the phase6mvp_ snapshot taken before overnight step 8 overwrote the v1 outputs.
    mv1 = out_dir / "phase6mvp_mukachevo_predictions.csv"
    if not mv1.exists():
        mv1 = out_dir / "phase6_mukachevo_predictions.csv"
    mv2 = out_dir / "phase6v2_mukachevo_predictions.csv"
    if mv1.exists() and mv2.exists():
        import pandas as pd
        a = pd.read_csv(mv1); b = pd.read_csv(mv2)
        join = a.merge(b, on="osm_id", suffixes=("_mvp", "_full"))
        lines.append("## Mukachevo: MVP-model vs full-model\n")
        lines.append("| Metric | MVP (3-AOI) | Full (18-AOI) |")
        lines.append("|---|---|---|")
        for sub, label in [(join[join["in_flex_parcel_mvp"]], "Flex parcel (3 bldgs)"),
                           (join[~join["in_flex_parcel_mvp"]], "Rest of town")]:
            lines.append(f"| {label} mean P | "
                         f"{_fmt_f(sub['prob_damage_mvp'].mean())} | "
                         f"{_fmt_f(sub['prob_damage_full'].mean())} |")
            lines.append(f"| {label} median P | "
                         f"{_fmt_f(sub['prob_damage_mvp'].median())} | "
                         f"{_fmt_f(sub['prob_damage_full'].median())} |")
        lines.append("")

    # ----- File inventory -----------------------------------------------
    lines.append("## Files to look at\n")
    key_files = [
        "outputs/phase7_demo_map.html",
        "outputs/phase6v2_mukachevo_map.html",
        "outputs/baseline_gbm_eval.png",
        "outputs/baseline_cnn_eval.png",
        "outputs/mukachevo_before_after.png",
        "outputs/mukachevo_change_maps.png",
        "outputs/phase4_example_chips.png",
        "outputs/phase6_mukachevo_summary.png",
        "outputs/kremenchuk_predictions.csv",
        "outputs/overnight_summary.md",
    ]
    for f in key_files:
        p = Path(f)
        lines.append(f"- [{'✓' if p.exists() else ' '}] `{f}`"
                     f"{'  (' + str(p.stat().st_size // 1024) + ' KB)' if p.exists() else ''}")
    lines.append("")

    OUT.write_text("\n".join(lines))
    print(f"Wrote {OUT}")
    print()
    print("\n".join(lines[-20:]))


if __name__ == "__main__":
    main()
