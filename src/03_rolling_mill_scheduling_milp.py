"""
03_rolling_mill_scheduling_milp.py
----------------------------------
Stage 2: 4-Week Multi-Period Steelmaking-to-Rolling Mill Campaign Scheduling MILP (PuLP / CBC)
- Links Blast Furnace / Melt Shop liquid-steel capacity, rolling-mill hours, finished goods
  inventory balance, holding costs, and binary campaign setup decisions y_{p,t}.
- OR Showcase — Formulation Tightness:
    Compares Weak Big-M (M = 50,000 t) vs. Tightened Exact Bound M_{p,t} on:
      * LP relaxation bound
      * Integrality gap (%)
      * Branch-and-bound nodes (from CBC log)
      * Runtime (seconds)
- Benchmarks optimal MILP schedule against a Greedy myopic baseline (highest-margin item
  first, ignoring campaign changeover/setup penalties).
- Outputs CSV/JSON results + high-resolution 300 DPI 2-panel chart.
"""

from pathlib import Path
import json
import re
import time
import numpy as np
import pandas as pd
import pulp
import matplotlib.pyplot as plt
import seaborn as sns

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "outputs" / "results"
CHARTS_DIR = ROOT / "outputs" / "charts"

WEEKS = [1, 2, 3, 4]
WEEK_LIQUID_STEEL_CAP_T = 108000.0   # Weekly Melt Shop liquid steel available for rolling (t)
WEEK_MILL_HOURS_CAP = 710.0          # Aggregate rolling-mill campaign + rolling hrs / week (tight in W2!)
WEAK_BIG_M = 50000.0                 # Intentionally oversized valid M (product stand cap <= 48,000)

# Per-product weekly rolling-stand physical upper bounds (all <= 50,000 so M=50,000 is strictly valid)
STAND_WEEK_CAP_T = {
    "REB": 48000.0,
    "WRD": 44000.0,
    "STR": 40000.0,
    "SPB": 34000.0,
}


def compute_tight_bounds(df: pd.DataFrame) -> dict:
    """Compute valid, exact per-product per-week upper bounds M_{p,t}."""
    bounds = {}
    for _, r in df.iterrows():
        p = r["product_id"]
        demands = {t: float(r[f"demand_w{t}_t"]) for t in WEEKS}
        inv0 = float(r["initial_inventory_t"])
        min_end = float(r["min_ending_inv_t"])
        hrs_cap = (WEEK_MILL_HOURS_CAP - float(r["setup_hours"])) / float(r["rolling_hrs_per_t"])
        liq_cap = WEEK_LIQUID_STEEL_CAP_T * float(r["yield_factor"])
        for t in WEEKS:
            # Exact valid tight bound: remaining demand + closing safety buffer - initial stock (if t==1)
            rem_demand = sum(demands[k] for k in WEEKS if k >= t) + min_end
            if t == 1:
                rem_demand = max(0.0, rem_demand - inv0)
            bounds[(p, t)] = min(rem_demand, STAND_WEEK_CAP_T[p], hrs_cap, liq_cap)
    return bounds


def build_milp(df: pd.DataFrame, tight: bool = True, relaxed: bool = False):
    """Build either Weak Big-M or Tightened Campaign Scheduling MILP (or its LP relaxation)."""
    products = df["product_id"].tolist()
    meta = df.set_index("product_id").to_dict("index")
    tight_M = compute_tight_bounds(df)

    name = (
        f"Campaign_{'Tight' if tight else 'WeakBigM'}_{'LP' if relaxed else 'MILP'}"
    )
    prob = pulp.LpProblem(name, pulp.LpMaximize)

    y_cat = "Continuous" if relaxed else "Binary"
    x = {
        (p, t): pulp.LpVariable(f"prod_{p}_w{t}", lowBound=0.0, upBound=STAND_WEEK_CAP_T[p], cat="Continuous")
        for p in products for t in WEEKS
    }
    inv = {
        (p, t): pulp.LpVariable(f"inv_{p}_w{t}", lowBound=0.0, cat="Continuous")
        for p in products for t in WEEKS
    }
    y = {
        (p, t): pulp.LpVariable(f"setup_{p}_w{t}", lowBound=0.0, upBound=1.0, cat=y_cat)
        for p in products for t in WEEKS
    }

    # Objective: Maximize Total Contribution Margin - Campaign Setup Costs - Inventory Holding Costs
    total_margin = pulp.lpSum(meta[p]["margin_inr_per_t"] * x[(p, t)] for p in products for t in WEEKS)
    total_setup = pulp.lpSum(meta[p]["setup_cost_inr"] * y[(p, t)] for p in products for t in WEEKS)
    total_hold = pulp.lpSum(meta[p]["holding_cost_inr_per_t_wk"] * inv[(p, t)] for p in products for t in WEEKS)
    prob += (total_margin - total_setup - total_hold, "Net_Campaign_Profit_INR")

    for p in products:
        inv0 = float(meta[p]["initial_inventory_t"])
        min_end = float(meta[p]["min_ending_inv_t"])
        for t in WEEKS:
            dem_t = float(meta[p][f"demand_w{t}_t"])
            prev_inv = inv0 if t == 1 else inv[(p, t - 1)]

            # Inventory mass balance
            prob += (inv[(p, t)] == prev_inv + x[(p, t)] - dem_t, f"InvBal_{p}_w{t}")

            # End-of-horizon safety stock target (prevents artificial W4 overproduction artifact;
            # ensures exact order-book fulfillment so remaining-demand tight bound M_{p,t} is valid!)
            if t == max(WEEKS):
                prob += (inv[(p, t)] == min_end, f"EndInvTarget_{p}_w{t}")

            # Linking constraint: Weak Big-M vs Tightened Bound
            M_val = tight_M[(p, t)] if tight else WEAK_BIG_M
            prob += (x[(p, t)] <= M_val * y[(p, t)], f"Link_{p}_w{t}")

    for t in WEEKS:
        # Melt shop liquid-steel capacity linking steelmaking -> rolling
        prob += (
            pulp.lpSum(x[(p, t)] / float(meta[p]["yield_factor"]) for p in products) <= WEEK_LIQUID_STEEL_CAP_T,
            f"Cap_LiquidSteel_w{t}",
        )
        # Aggregate rolling-mill hours (production hours + campaign changeover hours)
        prob += (
            pulp.lpSum(
                float(meta[p]["rolling_hrs_per_t"]) * x[(p, t)] + float(meta[p]["setup_hours"]) * y[(p, t)]
                for p in products
            ) <= WEEK_MILL_HOURS_CAP,
            f"Cap_MillHours_w{t}",
        )

    return prob, x, inv, y, tight_M


def parse_cbc_log(log_path: Path) -> dict:
    """Extract B&B node count and iterations from CBC solver log."""
    text = log_path.read_text(encoding="utf-8", errors="ignore") if log_path.exists() else ""
    nodes = None
    iters = None
    m_nodes = re.search(r"Enumerated nodes:\s*(\d+)", text)
    if m_nodes:
        nodes = int(m_nodes.group(1))
    m_iters = re.search(r"Total iterations:\s*(\d+)", text)
    if m_iters:
        iters = int(m_iters.group(1))
    return {"bnb_nodes": nodes if nodes is not None else 0, "simplex_iters": iters if iters is not None else 0}


def solve_and_profile(df: pd.DataFrame, tight: bool, label: str) -> dict:
    """Solve LP relaxation and full MILP, reporting tightness metrics and solver stats."""
    # LP relaxation
    lp_prob, _, _, _, _ = build_milp(df, tight=tight, relaxed=True)
    lp_status = pulp.LpStatus[lp_prob.solve(pulp.PULP_CBC_CMD(msg=False))]
    lp_obj_cr = float(pulp.value(lp_prob.objective)) / 1e7

    # Full MILP (measure wall time + capture CBC B&B node log)
    milp_prob, x, inv, y, tight_M = build_milp(df, tight=tight, relaxed=False)
    log_path = RESULTS_DIR / f"_cbc_{'tight' if tight else 'weak'}.log"
    t0 = time.perf_counter()
    # Disable cuts only? No, keep default CBC so runtime reflects real solver behavior!
    # For pure formulation comparison, LP relaxation bound is independent of CBC cuts.
    # Note: tight bound formulation uses valid demand + capacity caps; set gapRel=0 for exact parity
    milp_status = pulp.LpStatus[
        milp_prob.solve(pulp.PULP_CBC_CMD(msg=False, gapRel=0.0, logPath=str(log_path)))
    ]
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    cbc_stats = parse_cbc_log(log_path)
    if log_path.exists():
        log_path.unlink()

    milp_obj_cr = float(pulp.value(milp_prob.objective)) / 1e7
    gap_pct = 100.0 * (lp_obj_cr - milp_obj_cr) / abs(milp_obj_cr)

    meta = df.set_index("product_id").to_dict("index")
    products = df["product_id"].tolist()

    margin_cr = sum(meta[p]["margin_inr_per_t"] * pulp.value(x[(p, t)]) for p in products for t in WEEKS) / 1e7
    setup_cr = sum(meta[p]["setup_cost_inr"] * pulp.value(y[(p, t)]) for p in products for t in WEEKS) / 1e7
    hold_cr = sum(meta[p]["holding_cost_inr_per_t_wk"] * pulp.value(inv[(p, t)]) for p in products for t in WEEKS) / 1e7
    setup_count = int(round(sum(pulp.value(y[(p, t)]) for p in products for t in WEEKS)))
    setup_hours = sum(meta[p]["setup_hours"] * pulp.value(y[(p, t)]) for p in products for t in WEEKS)

    schedule = []
    for p in products:
        for t in WEEKS:
            prod_val = float(pulp.value(x[(p, t)]))
            inv_val = float(pulp.value(inv[(p, t)]))
            y_val = int(round(float(pulp.value(y[(p, t)]))))
            schedule.append(
                {
                    "product_id": p,
                    "product_name": meta[p]["product_name"],
                    "week": t,
                    "demand_t": float(meta[p][f"demand_w{t}_t"]),
                    "production_t": round(prod_val, 1),
                    "ending_inv_t": round(inv_val, 1),
                    "setup_flag": y_val,
                    "setup_hours": round(y_val * float(meta[p]["setup_hours"]), 1),
                    "liquid_steel_req_t": round(prod_val / float(meta[p]["yield_factor"]), 1),
                    "tight_bound_M_t": round(tight_M[(p, t)], 1),
                }
            )

    return {
        "formulation": label,
        "lp_status": lp_status,
        "milp_status": milp_status,
        "lp_relaxation_cr": round(lp_obj_cr, 4),
        "milp_optimal_cr": round(milp_obj_cr, 4),
        "integrality_gap_pct": round(gap_pct, 3),
        "solve_time_ms": round(elapsed_ms, 1),
        "bnb_nodes": cbc_stats["bnb_nodes"],
        "simplex_iters": cbc_stats["simplex_iters"],
        "margin_cr": round(margin_cr, 3),
        "setup_cost_cr": round(setup_cr, 3),
        "holding_cost_cr": round(hold_cr, 3),
        "net_profit_cr": round(milp_obj_cr, 3),
        "total_setups": setup_count,
        "total_setup_hours": round(setup_hours, 1),
        "schedule_df": pd.DataFrame(schedule),
    }


def run_greedy_baseline(df: pd.DataFrame) -> dict:
    """Greedy myopic baseline: satisfy demand week-by-week in descending margin order,
    ignoring campaign setup/changeover consolidation across weeks.
    """
    ordered = df.sort_values("margin_inr_per_t", ascending=False).copy()
    inv = {r["product_id"]: float(r["initial_inventory_t"]) for _, r in df.iterrows()}

    margin_inr = 0.0
    setup_inr = 0.0
    hold_inr = 0.0
    setup_count = 0
    setup_hours = 0.0

    for t in WEEKS:
        rem_liq = WEEK_LIQUID_STEEL_CAP_T
        rem_hrs = WEEK_MILL_HOURS_CAP
        for _, r in ordered.iterrows():
            p = r["product_id"]
            dem = float(r[f"demand_w{t}_t"])
            min_end = float(r["min_ending_inv_t"]) if t == max(WEEKS) else 0.0
            needed = max(0.0, dem + min_end - inv[p])

            if needed > 0.1:
                # Myopic: run a campaign in week t as soon as needed (no lookahead batching)
                max_by_hrs = max(0.0, (rem_hrs - float(r["setup_hours"])) / float(r["rolling_hrs_per_t"]))
                max_by_liq = rem_liq * float(r["yield_factor"])
                prod = min(needed, STAND_WEEK_CAP_T[p], max_by_hrs, max_by_liq)
                if prod > 0.1:
                    setup_count += 1
                    setup_inr += float(r["setup_cost_inr"])
                    setup_hours += float(r["setup_hours"])
                    rem_hrs -= float(r["setup_hours"]) + prod * float(r["rolling_hrs_per_t"])
                    rem_liq -= prod / float(r["yield_factor"])
                    margin_inr += prod * float(r["margin_inr_per_t"])
                    inv[p] = max(0.0, inv[p] + prod - dem)
                else:
                    inv[p] = max(0.0, inv[p] - dem)
            else:
                inv[p] = max(0.0, inv[p] - dem)

            hold_inr += max(0.0, inv[p]) * float(r["holding_cost_inr_per_t_wk"])

    net_cr = (margin_inr - setup_inr - hold_inr) / 1e7
    return {
        "policy": "Greedy Myopic Baseline",
        "margin_cr": round(margin_inr / 1e7, 3),
        "setup_cost_cr": round(setup_inr / 1e7, 3),
        "holding_cost_cr": round(hold_inr / 1e7, 3),
        "net_profit_cr": round(net_cr, 3),
        "total_setups": setup_count,
        "total_setup_hours": round(setup_hours, 1),
    }


def plot_stage2_chart(sched_df: pd.DataFrame, weak_res: dict, tight_res: dict, greedy_res: dict) -> Path:
    """2-panel 300 DPI chart: 4-week campaign schedule + LP Tightness & Profit Benchmark."""
    sns.set_theme(style="whitegrid", context="notebook")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 6.4), gridspec_kw={"width_ratios": [1.15, 1.05]})
    fig.patch.set_facecolor("white")

    # Panel 1: 4-Week Stacked Production & Ending Inventory Overlay
    prod_order = ["REB", "WRD", "STR", "SPB"]
    prod_labels = {"REB": "Rebars (TMT)", "WRD": "Wire Rods", "STR": "Structurals", "SPB": "Special Bars"}
    prod_colors = {"REB": "#1f4e79", "WRD": "#2e8b57", "STR": "#e09f3e", "SPB": "#9e2a2b"}

    setup_counts = [int(sched_df[sched_df["week"] == w]["setup_flag"].sum()) for w in WEEKS]
    w_labels = [f"Week {w}\n({sc} setups)" for w, sc in zip(WEEKS, setup_counts)]
    x = np.arange(len(WEEKS))
    bottom = np.zeros(len(WEEKS))

    tot_inv = np.array([
        sched_df[sched_df["week"] == w]["ending_inv_t"].sum() / 1000.0 for w in WEEKS
    ])
    tot_dem = np.array([
        sched_df[sched_df["week"] == w]["demand_t"].sum() / 1000.0 for w in WEEKS
    ])
    inv_y_max = max(tot_inv.max() * 1.25, 25.0)
    prod_y_max = max((sched_df.groupby("week")["production_t"].sum().max() / 1000.0), tot_dem.max()) * 1.24
    # Map inv line into primary axis coords to nudge bar labels away from collisions
    inv_on_primary = tot_inv * (prod_y_max / inv_y_max)

    for p in prod_order:
        vals = np.array([
            float(sched_df[(sched_df["product_id"] == p) & (sched_df["week"] == w)]["production_t"].iloc[0]) / 1000.0
            for w in WEEKS
        ])
        ax1.bar(x, vals, width=0.58, bottom=bottom, color=prod_colors[p], edgecolor="white", linewidth=0.9, label=prod_labels[p], zorder=2)
        for i, v in enumerate(vals):
            if v >= 10.0:
                ly = bottom[i] + v / 2.0
                if abs(ly - inv_on_primary[i]) < 7.0:
                    # Nudge label cleanly upward/downward inside the same bar segment
                    if bottom[i] + v - inv_on_primary[i] > inv_on_primary[i] - bottom[i]:
                        ly = min(bottom[i] + v - 4.0, inv_on_primary[i] + 6.5)
                    else:
                        ly = max(bottom[i] + 4.0, inv_on_primary[i] - 6.5)
                ax1.text(x[i], ly, f"{v:.1f}k", ha="center", va="center", color="white", fontsize=8.3, fontweight="bold", zorder=3)
        bottom += vals

    ax1.plot(x, tot_dem, color="#111827", linestyle="--", marker="o", linewidth=1.8, markersize=6, label="Weekly Demand (kt)", zorder=5)
    ax1_r = ax1.twinx()
    ax1_r.plot(x, tot_inv, color="#7b2cbf", linestyle="-", marker="D", linewidth=2.2, markersize=6.5, label="Ending FG Inv (kt)", zorder=6,
               markeredgecolor="white", markeredgewidth=0.9)
    ax1_r.set_ylabel("Total Ending Inventory (kt)", fontsize=9.5, fontweight="bold", color="#7b2cbf")
    ax1_r.tick_params(axis="y", labelcolor="#7b2cbf")
    ax1_r.set_ylim(0, inv_y_max)
    ax1_r.grid(False)

    ax1.set_xticks(x)
    ax1.set_xticklabels(w_labels, fontsize=9.6, fontweight="bold")
    ax1.set_ylabel("Finished Steel Production (thousand tonnes)", fontsize=10, fontweight="bold")
    ax1.set_ylim(0, prod_y_max)
    ax1.set_title("A. Optimal 4-Week Rolling Campaign Schedule\n(Production, Demand & Inventory Balance)", fontsize=11.5, fontweight="bold", pad=12)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1_r.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3, frameon=False, fontsize=8.2)
    ax1.spines["top"].set_visible(False)
    ax1_r.spines["top"].set_visible(False)

    # Panel 2: LP Relaxation Tightness & Net Profit Comparison
    cats = ["Greedy Myopic\nBaseline", "Optimal MILP\n(Integer z*)", "Tightened Bound\nLP Relaxation", "Weak Big-M\nLP Relaxation"]
    vals = [
        greedy_res["net_profit_cr"],
        tight_res["milp_optimal_cr"],
        tight_res["lp_relaxation_cr"],
        weak_res["lp_relaxation_cr"],
    ]
    bar_cols = ["#94a3b8", "#1b5e20", "#0284c7", "#d97706"]
    xpos = np.arange(len(cats))
    bars = ax2.bar(xpos, vals, width=0.56, color=bar_cols, edgecolor="white", linewidth=0.9)

    y_min = min(vals) - 4.0
    y_max = max(vals) + 4.0
    ax2.set_ylim(y_min, y_max)

    for i, v in enumerate(vals):
        extra = ""
        if i == 2:
            extra = f"\nGap: {tight_res['integrality_gap_pct']:.2f}%"
        elif i == 3:
            extra = f"\nGap: {weak_res['integrality_gap_pct']:.2f}%"
        elif i == 1:
            uplift = tight_res["net_profit_cr"] - greedy_res["net_profit_cr"]
            extra = f"\n(+₹{uplift:.2f} Cr)"
        ax2.text(xpos[i], v + 0.35, f"₹{v:.2f} Cr{extra}", ha="center", va="bottom", fontsize=8.7, fontweight="bold", color="#1a1a1a")

    ax2.axhline(tight_res["milp_optimal_cr"], color="#1b5e20", linestyle=":", linewidth=1.2, alpha=0.8)
    ax2.set_xticks(xpos)
    ax2.set_xticklabels(cats, fontsize=9.2, fontweight="bold")
    ax2.set_ylabel("4-Week Net Profit Objective (₹ Crore)", fontsize=10, fontweight="bold")
    ax2.set_title("B. Formulation Tightness & Baseline Comparison\n(LP Relaxation Bound vs. Integer Optimum)", fontsize=11.5, fontweight="bold", pad=12)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    gap_red = (
        100.0 * (weak_res["integrality_gap_pct"] - tight_res["integrality_gap_pct"]) / weak_res["integrality_gap_pct"]
        if weak_res["integrality_gap_pct"] > 0 else 0.0
    )
    setup_hrs_saved = greedy_res["total_setup_hours"] - tight_res["total_setup_hours"]
    foot = (
        f"OR Tightening Result: Integrality gap narrowed from {weak_res['integrality_gap_pct']:.2f}% (Weak Big-M=50k) "
        f"to {tight_res['integrality_gap_pct']:.2f}% (Tight M_pt) — {gap_red:.1f}% gap reduction  |  "
        f"Changeover hrs saved vs. Greedy: {setup_hrs_saved:.1f} hrs"
    )
    fig.suptitle(
        "RINL Vizag Steel — Stage 2: 4-Week Rolling Mill Campaign MILP & Formulation Tightness",
        fontsize=14,
        fontweight="bold",
        y=0.98,
    )
    fig.text(0.5, 0.012, foot, ha="center", fontsize=8.9, color="#333333",
             bbox=dict(boxstyle="round,pad=0.35", fc="#f1f5f9", ec="#94a3b8", lw=0.9))

    plt.tight_layout(rect=[0.0, 0.06, 1.0, 0.93])
    out_path = CHARTS_DIR / "02_rolling_mill_campaign_milp.png"
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(DATA_DIR / "mill_products_demand.csv")

    weak_res = solve_and_profile(df, tight=False, label="Weak Big-M (M=50,000 t)")
    tight_res = solve_and_profile(df, tight=True, label="Tightened Bound (Exact M_pt)")
    greedy_res = run_greedy_baseline(df)

    assert weak_res["milp_status"] == "Optimal" and tight_res["milp_status"] == "Optimal"
    assert abs(weak_res["milp_optimal_cr"] - tight_res["milp_optimal_cr"]) < 1e-3, "Weak and Tight integer optima must match!"

    # Save schedule and formulation comparison tables
    tight_res["schedule_df"].to_csv(RESULTS_DIR / "stage2_campaign_schedule.csv", index=False)

    comp_rows = [
        {k: v for k, v in weak_res.items() if k != "schedule_df"},
        {k: v for k, v in tight_res.items() if k != "schedule_df"},
    ]
    pd.DataFrame(comp_rows).to_csv(RESULTS_DIR / "stage2_formulation_tightness.csv", index=False)

    profit_uplift_cr = tight_res["net_profit_cr"] - greedy_res["net_profit_cr"]
    annualized_uplift_cr = profit_uplift_cr * (52.0 / 4.0)
    gap_reduction_pct = (
        100.0 * (weak_res["integrality_gap_pct"] - tight_res["integrality_gap_pct"]) / weak_res["integrality_gap_pct"]
        if weak_res["integrality_gap_pct"] > 0 else 0.0
    )

    summary = {
        "stage": "Stage 2: Multi-Period Steel-to-Rolling Mill Campaign MILP",
        "solver": "PuLP CBC",
        "horizon_weeks": 4,
        "week_liquid_steel_cap_t": WEEK_LIQUID_STEEL_CAP_T,
        "week_mill_hours_cap": WEEK_MILL_HOURS_CAP,
        "weak_big_m": {k: v for k, v in weak_res.items() if k != "schedule_df"},
        "tight_bound": {k: v for k, v in tight_res.items() if k != "schedule_df"},
        "greedy_baseline": greedy_res,
        "profit_uplift_4wk_cr": round(profit_uplift_cr, 3),
        "profit_uplift_annualized_cr": round(annualized_uplift_cr, 2),
        "setup_hours_saved_4wk": round(greedy_res["total_setup_hours"] - tight_res["total_setup_hours"], 1),
        "setups_avoided_4wk": int(greedy_res["total_setups"] - tight_res["total_setups"]),
        "integrality_gap_reduction_pct": round(gap_reduction_pct, 2),
    }
    with open(RESULTS_DIR / "stage2_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    chart_path = plot_stage2_chart(tight_res["schedule_df"], weak_res, tight_res, greedy_res)

    print(f"[03_rolling_mill_scheduling_milp] Status: {tight_res['milp_status']} (Weak & Tight match)")
    print(f"  Greedy Baseline : Net Profit Rs {greedy_res['net_profit_cr']:.2f} Cr | Setups={greedy_res['total_setups']} ({greedy_res['total_setup_hours']:.1f} hrs)")
    print(f"  Optimal MILP    : Net Profit Rs {tight_res['net_profit_cr']:.2f} Cr | Setups={tight_res['total_setups']} ({tight_res['total_setup_hours']:.1f} hrs)")
    print(f"  Uplift (4-wk)   : +Rs {profit_uplift_cr:.2f} Cr (Annualized: +Rs {annualized_uplift_cr:.1f} Cr/yr)")
    print(f"  Weak Big-M LP   : Rs {weak_res['lp_relaxation_cr']:.3f} Cr | Gap={weak_res['integrality_gap_pct']:.2f}% | Nodes={weak_res['bnb_nodes']} | {weak_res['solve_time_ms']:.1f} ms")
    print(f"  Tight Bound LP  : Rs {tight_res['lp_relaxation_cr']:.3f} Cr | Gap={tight_res['integrality_gap_pct']:.2f}% | Nodes={tight_res['bnb_nodes']} | {tight_res['solve_time_ms']:.1f} ms")
    print(f"  Chart Saved     : {chart_path}")


if __name__ == "__main__":
    main()
