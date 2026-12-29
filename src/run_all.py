"""
run_all.py
----------
Master orchestrator running all 4 scripts sequentially and printing a clean
Executive KPI Summary Table synthesized from the saved JSON outputs.
"""

from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
RESULTS_DIR = ROOT / "outputs" / "results"

SCRIPTS = [
    "01_generate_data.py",
    "02_blending_procurement_lp.py",
    "03_rolling_mill_scheduling_milp.py",
    "04_conveyor_oee_maintenance_milp.py",
]


def run_stage(script_name: str) -> None:
    print(f"\n{'=' * 78}")
    print(f"RUNNING: src/{script_name}")
    print(f"{'=' * 78}")
    res = subprocess.run([sys.executable, str(SRC_DIR / script_name)], check=True)
    if res.returncode != 0:
        raise RuntimeError(f"Script failed: {script_name}")


def print_executive_summary() -> None:
    with open(RESULTS_DIR / "stage1_summary.json", encoding="utf-8") as f:
        s1 = json.load(f)
    with open(RESULTS_DIR / "stage2_summary.json", encoding="utf-8") as f:
        s2 = json.load(f)
    with open(RESULTS_DIR / "stage3_summary.json", encoding="utf-8") as f:
        s3 = json.load(f)

    pm_opt = s3["strategic_options"][1]
    cap_opt = s3["strategic_options"][2]
    b = s3["bottleneck"]
    ll = s3["littles_law_buffer"]
    sm = s3["maintenance_shift_milp"]

    rows = [
        ("Stage 1 — Blending LP", "Solver Status", s1["solver_status"]),
        ("Stage 1 — Blending LP", "Optimal vs. Naive Savings", f"Rs {s1['savings_cr_yr']:,.2f} Cr/yr (-{s1['savings_pct']:.2f}%)"),
        ("Stage 1 — Blending LP", "Cost per Tonne Hot Metal", f"Rs {s1['optimal_metrics']['cost_per_t_hm_inr']:,.0f}/t (vs. Rs {s1['naive_metrics']['cost_per_t_hm_inr']:,.0f}/t)"),
        ("Stage 1 — Monte Carlo", "LP P50 / P95 Annual Spend", f"Rs {s1['monte_carlo']['opt_p50_cr_yr']:,.0f} / Rs {s1['monte_carlo']['opt_p95_cr_yr']:,.0f} Cr/yr"),
        ("Stage 2 — Campaign MILP", "Solver Status (Weak/Tight)", f"{s2['weak_big_m']['milp_status']} / {s2['tight_bound']['milp_status']}"),
        ("Stage 2 — Campaign MILP", "Profit Uplift vs. Greedy", f"+Rs {s2['profit_uplift_4wk_cr']:.2f} Cr/4wk (+Rs {s2['profit_uplift_annualized_cr']:,.1f} Cr/yr)"),
        ("Stage 2 — Campaign MILP", "Setup Time Saved (4-wk)", f"{s2['setup_hours_saved_4wk']:.1f} hrs ({s2['setups_avoided_4wk']} changeovers)"),
        ("Stage 2 — Tightness", "Integrality Gap (Weak -> Tight)", f"{s2['weak_big_m']['integrality_gap_pct']:.2f}% -> {s2['tight_bound']['integrality_gap_pct']:.2f}% (-{s2['integrality_gap_reduction_pct']:.1f}%)"),
        ("Stage 3 — OEE Diagnostic", "Bottleneck Line & OEE", f"{b['stage_name']} ({b['oee_pct']:.1f}% OEE, {b['effective_hm_tpd']:,.0f} tpd)"),
        ("Stage 3 — Little's Law", "Buffer Cover vs. Safe Target", f"{ll['current_buffer_cover_hrs']:.1f} h vs. {ll['target_insulation_hrs']:.1f} h (Deficit {ll['buffer_deficit_vs_safe_t']:,.0f} t)"),
        ("Stage 3 — Option 2 (PM+CBM*)", "3-Yr ROI & Payback (*assumed)", f"{pm_opt['three_yr_roi_pct']:,.1f}% ROI | {pm_opt['payback_months']:.1f} mo | Rs {pm_opt['net_annual_benefit_cr_yr']:.1f} Cr/yr"),
        ("Stage 3 — Option 3 (Bypass)", "3-Yr ROI & Payback (Rs 65 Cr)", f"{cap_opt['three_yr_roi_pct']:,.1f}% ROI | {cap_opt['payback_months']:.1f} mo | Rs {cap_opt['net_annual_benefit_cr_yr']:.1f} Cr/yr"),
        ("Stage 3 — Shift MILP", "Status & Weekly Labor Cost", f"{sm['solver_status']} | Rs {sm['weekly_labor_cost_inr']:,.0f}/wk ({sm['total_assigned_ot_shifts']} OT)"),
    ]

    print(f"\n{'=' * 78}")
    print("EXECUTIVE KPI SUMMARY — RINL VIZAG STEEL OR & IE TURNAROUND CASE STUDY")
    print(f"{'=' * 78}")
    print(f"{'Stage / Workstream':<28s} | {'KPI Metric':<31s} | {'Value'}")
    print(f"{'-' * 28}-+-{'-' * 31}-+-{'-' * 32}")
    for st, kpi, val in rows:
        print(f"{st:<28s} | {kpi:<31s} | {val}")
    print(f"{'=' * 78}")


def main() -> None:
    for script in SCRIPTS:
        run_stage(script)
    print_executive_summary()


if __name__ == "__main__":
    main()
