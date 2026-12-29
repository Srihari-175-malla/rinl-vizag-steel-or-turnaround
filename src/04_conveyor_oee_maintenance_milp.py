"""
04_conveyor_oee_maintenance_milp.py
-----------------------------------
Stage 3: Conveyor Reliability, OEE Bottleneck Diagnostics, Little's Law WIP Sizing,
Capex vs. Preventive Maintenance ROI, and 7-Day x 3-Shift Maintenance Crew Scheduling MILP.

- Calculates OEE = Availability x Performance x Quality across 8 RMHP & plant stages.
- Identifies bottleneck conveyor RMHP_BC4_HIGH dragging daily output below 19,000 tpd HM.
- Applies Little's Law (L = lambda * W) to quantify live surge stockpile deficit.
- Evaluates 3 strategic reliability options over a 3-year horizon (ROI & Payback).
- Solves a 7-day x 3-shift Maintenance Crew Scheduling MILP in PuLP (CBC):
    * Meets baseline CM + locked-in PM window technician requirements on BC-4
    * Max 5 regular shifts/week (+ at most 1 OT shift/week)
    * At most 1 shift/day
    * Prohibits back-to-back Night (S3) -> Morning (S1) clopening turnarounds
    * Minimizes regular + overtime + night-differential labor cost
- Outputs CSV/JSON results + high-resolution 300 DPI 2-panel chart.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd
import pulp
import matplotlib.pyplot as plt
import seaborn as sns

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "outputs" / "results"
CHARTS_DIR = ROOT / "outputs" / "charts"

VIABILITY_TARGET_TPD = 19000.0
POST_REVIVAL_TARGET_TPD = 19400.0
CONTRIBUTION_MARGIN_PER_T_HM = 1100.0  # INR/t HM incremental EBITDA margin (non-captive-ore steelmaker)
OPERATING_DAYS_PER_YEAR = 340          # Active production days net of planned annual outages
NUM_TECHNICIANS = 26                   # Lean RMHP mechanical/electrical/splicing pool (26*5=130 reg < 137 req)


def compute_oee_diagnostics(df: pd.DataFrame) -> pd.DataFrame:
    """Compute Availability, Performance, Quality, OEE, and effective HM-equiv throughput."""
    out = df.copy()
    out["operating_hrs_day"] = out["planned_hrs_per_day"] - out["unplanned_dt_hrs_day"] - out["changeover_hrs_day"]
    out["availability_pct"] = 100.0 * out["operating_hrs_day"] / out["planned_hrs_per_day"]
    out["oee_pct"] = (
        (out["availability_pct"] / 100.0)
        * (out["performance_eff_pct"] / 100.0)
        * (out["quality_yield_pct"] / 100.0)
        * 100.0
    )
    out["effective_hm_tpd"] = out["rated_tph"] * out["planned_hrs_per_day"] * (out["oee_pct"] / 100.0) * out["hm_equiv_factor"]
    out["loss_unplanned_pct"] = 100.0 * out["unplanned_dt_hrs_day"] / out["planned_hrs_per_day"]
    out["loss_changeover_pct"] = 100.0 * out["changeover_hrs_day"] / out["planned_hrs_per_day"]
    out["loss_perf_pct"] = (out["availability_pct"]) * (1.0 - out["performance_eff_pct"] / 100.0)
    out["loss_quality_pct"] = (out["availability_pct"] * out["performance_eff_pct"] / 100.0) * (1.0 - out["quality_yield_pct"] / 100.0)
    out["mtbf_avail_check_pct"] = 100.0 * out["mtbf_hrs"] / (out["mtbf_hrs"] + out["mttr_hrs"])
    out["gap_vs_19k_tpd"] = out["effective_hm_tpd"] - VIABILITY_TARGET_TPD
    return out


def compute_littles_law_buffer(oee_df: pd.DataFrame) -> dict:
    """Apply Little's Law L = lambda * W to size live surge stockpile for BF feed insulation."""
    bc4 = oee_df[oee_df["line_id"] == "RMHP_BC4_HIGH"].iloc[0]
    # Required steady-state burden flow rate (lambda) to sustain 19,400 tpd HM
    lambda_tph = (POST_REVIVAL_TARGET_TPD / float(bc4["hm_equiv_factor"])) / 24.0  # ~1,858 t/hr
    w_mean_hrs = float(bc4["mttr_hrs"])               # Mean repair duration (4.2 hrs)
    w_target_hrs = float(bc4["mttr_hrs"]) * 1.45      # Safety buffer factor (covers ~P80 outage, 6.09 hrs)
    l_mean_t = lambda_tph * w_mean_hrs
    l_target_t = lambda_tph * w_target_hrs
    l_current_t = float(bc4["wip_buffer_t"])
    w_current_hrs = l_current_t / lambda_tph
    return {
        "bottleneck_id": str(bc4["line_id"]),
        "bottleneck_name": str(bc4["stage_name"]),
        "feed_rate_lambda_tph": round(lambda_tph, 1),
        "mttr_mean_hrs": round(w_mean_hrs, 2),
        "target_insulation_hrs": round(w_target_hrs, 2),
        "required_buffer_mean_t": round(l_mean_t, 0),
        "required_buffer_safe_t": round(l_target_t, 0),
        "current_live_buffer_t": round(l_current_t, 0),
        "current_buffer_cover_hrs": round(w_current_hrs, 2),
        "buffer_deficit_vs_mttr_t": round(max(0.0, l_mean_t - l_current_t), 0),
        "buffer_deficit_vs_safe_t": round(max(0.0, l_target_t - l_current_t), 0),
        "existing_bin_capacity_t": float(bc4["wip_buffer_cap_t"]),
    }


def evaluate_strategic_options(oee_df: pd.DataFrame) -> pd.DataFrame:
    """Compare 3 strategic reliability interventions over a 3-year horizon."""
    bc4 = oee_df[oee_df["line_id"] == "RMHP_BC4_HIGH"].iloc[0]
    base_tpd = float(bc4["effective_hm_tpd"])
    base_unplanned_dt = float(bc4["unplanned_dt_hrs_day"])

    options = [
        {
            "option": "1. Reactive Baseline (Status Quo)",
            "capex_cr": 0.0,
            "annual_opex_incr_cr": 0.0,
            "new_unplanned_dt_hrs": base_unplanned_dt,
            "new_perf_pct": float(bc4["performance_eff_pct"]),
            "new_qual_pct": float(bc4["quality_yield_pct"]),
            "emergency_ot_cost_cr_yr": 4.8,
        },
        {
            "option": "2. PM + Condition Monitoring (Low-Capex)",
            "capex_cr": 14.5,       # Idler vibration/thermal CBM, hot-splice kits, chute liners & surge bin upgrade
            "annual_opex_incr_cr": 6.5,  # Scheduled PM crew, CBM sensors & spare belt stock
            "new_unplanned_dt_hrs": 1.85,
            "new_perf_pct": 92.6,
            "new_qual_pct": 98.2,
            "emergency_ot_cost_cr_yr": 1.1,
        },
        {
            "option": "3. Redundant Conveyor Bypass (Heavy Capex)",
            "capex_cr": 65.0,      # Full parallel bypass belt & transfer tower
            "annual_opex_incr_cr": 4.5,
            "new_unplanned_dt_hrs": 0.70,
            "new_perf_pct": 94.5,
            "new_qual_pct": 98.7,
            "emergency_ot_cost_cr_yr": 0.4,
        },
    ]

    # Note: System output is capped by the next bottleneck stage (~19,700–19,880 tpd HM)
    other_stages_min_tpd = float(oee_df[oee_df["line_id"] != "RMHP_BC4_HIGH"]["effective_hm_tpd"].min())

    rows = []
    for opt in options:
        op_hrs = float(bc4["planned_hrs_per_day"]) - opt["new_unplanned_dt_hrs"] - float(bc4["changeover_hrs_day"])
        avail = op_hrs / float(bc4["planned_hrs_per_day"])
        oee = avail * (opt["new_perf_pct"] / 100.0) * (opt["new_qual_pct"] / 100.0)
        bc4_hm = float(bc4["rated_tph"]) * float(bc4["planned_hrs_per_day"]) * oee * float(bc4["hm_equiv_factor"])
        plant_hm = min(bc4_hm, other_stages_min_tpd)

        tonnes_rec_yr = max(0.0, (plant_hm - base_tpd) * OPERATING_DAYS_PER_YEAR)
        gross_value_cr_yr = (tonnes_rec_yr * CONTRIBUTION_MARGIN_PER_T_HM) / 1e7
        ot_saved_cr_yr = 4.8 - opt["emergency_ot_cost_cr_yr"]
        net_annual_benefit_cr = gross_value_cr_yr + ot_saved_cr_yr - opt["annual_opex_incr_cr"]
        three_yr_net_cr = (3.0 * net_annual_benefit_cr) - opt["capex_cr"]

        if opt["capex_cr"] > 0:
            roi_3yr_pct = 100.0 * three_yr_net_cr / opt["capex_cr"]
            payback_months = (opt["capex_cr"] / net_annual_benefit_cr) * 12.0 if net_annual_benefit_cr > 0 else np.inf
        else:
            roi_3yr_pct = 0.0
            payback_months = 0.0

        rows.append(
            {
                "option": opt["option"],
                "capex_cr": opt["capex_cr"],
                "annual_opex_incr_cr": opt["annual_opex_incr_cr"],
                "bc4_oee_pct": round(oee * 100.0, 2),
                "bc4_hm_tpd": round(bc4_hm, 0),
                "system_hm_tpd": round(plant_hm, 0),
                "annual_hm_recovered_t": round(tonnes_rec_yr, 0),
                "avoided_downtime_value_cr_yr": round(gross_value_cr_yr + ot_saved_cr_yr, 2),
                "net_annual_benefit_cr_yr": round(net_annual_benefit_cr, 2),
                "three_yr_net_value_cr": round(three_yr_net_cr, 2),
                "three_yr_roi_pct": round(roi_3yr_pct, 1),
                "payback_months": round(payback_months, 1),
            }
        )
    return pd.DataFrame(rows)


def compute_pm_cbm_sensitivity(oee_df: pd.DataFrame) -> pd.DataFrame:
    """Sensitivity of Option 2 (PM + CBM) 3-yr ROI and payback to assumed uptime-gain realization."""
    bc4 = oee_df[oee_df["line_id"] == "RMHP_BC4_HIGH"].iloc[0]
    base_tpd = float(bc4["effective_hm_tpd"])
    base_dt = float(bc4["unplanned_dt_hrs_day"])
    base_perf = float(bc4["performance_eff_pct"])
    base_qual = float(bc4["quality_yield_pct"])
    other_stages_min_tpd = float(oee_df[oee_df["line_id"] != "RMHP_BC4_HIGH"]["effective_hm_tpd"].min())

    capex_cr = 14.5
    opex_incr_cr = 6.5
    target_dt, target_perf, target_qual = 1.85, 92.6, 98.2
    target_ot_saved_cr = 4.8 - 1.1

    rows = []
    for frac in [0.10, 0.25, 0.50, 0.75, 1.00]:
        new_dt = base_dt - frac * (base_dt - target_dt)
        new_perf = base_perf + frac * (target_perf - base_perf)
        new_qual = base_qual + frac * (target_qual - base_qual)
        op_hrs = float(bc4["planned_hrs_per_day"]) - new_dt - float(bc4["changeover_hrs_day"])
        avail = op_hrs / float(bc4["planned_hrs_per_day"])
        oee = avail * (new_perf / 100.0) * (new_qual / 100.0)
        bc4_hm = float(bc4["rated_tph"]) * float(bc4["planned_hrs_per_day"]) * oee * float(bc4["hm_equiv_factor"])
        plant_hm = min(bc4_hm, other_stages_min_tpd)
        tonnes_rec_yr = max(0.0, (plant_hm - base_tpd) * OPERATING_DAYS_PER_YEAR)
        gross_val_cr_yr = (tonnes_rec_yr * CONTRIBUTION_MARGIN_PER_T_HM) / 1e7
        ot_saved_cr_yr = frac * target_ot_saved_cr
        net_ann_cr = gross_val_cr_yr + ot_saved_cr_yr - opex_incr_cr
        three_yr_net_cr = 3.0 * net_ann_cr - capex_cr
        roi_3yr_pct = 100.0 * three_yr_net_cr / capex_cr
        payback_mo = (capex_cr / net_ann_cr) * 12.0 if net_ann_cr > 0 else float("inf")
        rows.append(
            {
                "realization_pct": int(round(frac * 100)),
                "unplanned_dt_hrs_day": round(new_dt, 2),
                "bc4_oee_pct": round(oee * 100.0, 2),
                "system_hm_tpd": round(plant_hm, 0),
                "hm_gain_tpd": round(plant_hm - base_tpd, 0),
                "net_annual_benefit_cr_yr": round(net_ann_cr, 2),
                "three_yr_net_value_cr": round(three_yr_net_cr, 2),
                "three_yr_roi_pct": round(roi_3yr_pct, 1),
                "payback_months": round(payback_mo, 1) if np.isfinite(payback_mo) else None,
            }
        )
    return pd.DataFrame(rows)


def solve_maintenance_shift_milp(shifts_df: pd.DataFrame) -> tuple[str, dict, pd.DataFrame]:
    """7-day x 3-shift Maintenance Crew Scheduling MILP in PuLP (CBC)."""
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    shift_codes = ["S1", "S2", "S3"]
    employees = [f"T{i+1:02d}" for i in range(NUM_TECHNICIANS)]

    req = {(r["day"], r["shift_code"]): int(r["total_crew_req"]) for _, r in shifts_df.iterrows()}
    reg_wage = {r["shift_code"]: float(r["reg_wage_inr_shift"]) for _, r in shifts_df.iterrows()}
    ot_wage = {r["shift_code"]: float(r["ot_wage_inr_shift"]) for _, r in shifts_df.iterrows()}
    night_diff = {r["shift_code"]: float(r["night_diff_inr_shift"]) for _, r in shifts_df.iterrows()}

    prob = pulp.LpProblem("Vizag_Steel_Maintenance_Shift_MILP", pulp.LpMinimize)

    r = {
        (e, d, s): pulp.LpVariable(f"reg_{e}_{d}_{s}", cat="Binary")
        for e in employees for d in days for s in shift_codes
    }
    o = {
        (e, d, s): pulp.LpVariable(f"ot_{e}_{d}_{s}", cat="Binary")
        for e in employees for d in days for s in shift_codes
    }

    # Tiny deterministic index tie-breaker (<= 0.01 INR) to prevent excessive CBC symmetry branching
    prob += (
        pulp.lpSum(
            (reg_wage[s] + night_diff[s]) * r[(e, d, s)]
            + (ot_wage[s] + night_diff[s]) * o[(e, d, s)]
            for e in employees for d in days for s in shift_codes
        ),
        "Total_Weekly_Labor_Cost_INR",
    )

    # 1. Coverage constraint: meet baseline CM + locked-in BC-4 PM window crew requirements
    for d in days:
        for s in shift_codes:
            prob += (
                pulp.lpSum(r[(e, d, s)] + o[(e, d, s)] for e in employees) >= req[(d, s)],
                f"Cover_{d}_{s}",
            )

    for e in employees:
        # 2. Max 1 shift per day per technician (no double shifts)
        for d in days:
            prob += (
                pulp.lpSum(r[(e, d, s)] + o[(e, d, s)] for s in shift_codes) <= 1,
                f"OneShiftPerDay_{e}_{d}",
            )

        # 3. Max 5 regular shifts/week & max 1 OT shift/week
        prob += (
            pulp.lpSum(r[(e, d, s)] for d in days for s in shift_codes) <= 5,
            f"Max5Reg_{e}",
        )
        prob += (
            pulp.lpSum(o[(e, d, s)] for d in days for s in shift_codes) <= 1,
            f"Max1OT_{e}",
        )

        # 4. No back-to-back Night (S3) -> next-day Morning (S1) turnaround (cyclic week)
        for d_idx, d in enumerate(days):
            next_d = days[(d_idx + 1) % 7]
            prob += (
                r[(e, d, "S3")] + o[(e, d, "S3")] + r[(e, next_d, "S1")] + o[(e, next_d, "S1")] <= 1,
                f"NoClopening_{e}_{d}",
            )

    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=30)
    status = pulp.LpStatus[prob.solve(solver)]

    total_reg = sum(pulp.value(r[(e, d, s)]) for e in employees for d in days for s in shift_codes)
    total_ot = sum(pulp.value(o[(e, d, s)]) for e in employees for d in days for s in shift_codes)
    total_cost_inr = float(pulp.value(prob.objective))
    reg_cost_inr = sum((reg_wage[s] + night_diff[s]) * pulp.value(r[(e, d, s)]) for e in employees for d in days for s in shift_codes)
    ot_cost_inr = sum((ot_wage[s] + night_diff[s]) * pulp.value(o[(e, d, s)]) for e in employees for d in days for s in shift_codes)

    slot_rows = []
    for _, row in shifts_df.iterrows():
        d, s = row["day"], row["shift_code"]
        reg_cnt = int(round(sum(pulp.value(r[(e, d, s)]) for e in employees)))
        ot_cnt = int(round(sum(pulp.value(o[(e, d, s)]) for e in employees)))
        slot_rows.append(
            {
                "day": d,
                "shift_code": s,
                "required_crew": int(row["total_crew_req"]),
                "pm_window_flag": int(row["pm_window_flag"]),
                "pm_task_desc": row["pm_task_desc"],
                "assigned_regular": reg_cnt,
                "assigned_overtime": ot_cnt,
                "assigned_total": reg_cnt + ot_cnt,
                "surplus": (reg_cnt + ot_cnt) - int(row["total_crew_req"]),
            }
        )
    roster_df = pd.DataFrame(slot_rows)

    metrics = {
        "solver_status": status,
        "crew_pool_size": NUM_TECHNICIANS,
        "total_required_person_shifts": int(shifts_df["total_crew_req"].sum()),
        "total_assigned_regular_shifts": int(round(total_reg)),
        "total_assigned_ot_shifts": int(round(total_ot)),
        "weekly_labor_cost_inr": round(total_cost_inr, 0),
        "weekly_reg_cost_inr": round(reg_cost_inr, 0),
        "weekly_ot_cost_inr": round(ot_cost_inr, 0),
        "annualized_labor_cost_cr": round((total_cost_inr * 52.0) / 1e7, 2),
        "ot_share_pct": round(100.0 * total_ot / max(1.0, total_reg + total_ot), 2),
    }
    return status, metrics, roster_df


def plot_stage3_chart(oee_df: pd.DataFrame, roster_df: pd.DataFrame, littles: dict, strat_df: pd.DataFrame) -> Path:
    """2-panel 300 DPI chart: Effective HM Throughput vs 19k Target + Shift Staffing Heatmap."""
    sns.set_theme(style="whitegrid", context="notebook")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 6.4), gridspec_kw={"width_ratios": [1.15, 1.0]})
    fig.patch.set_facecolor("white")

    # Panel 1: Stage-by-Stage Effective Hot-Metal Equivalent Output vs 19,000 tpd Viability Threshold
    plot_df = oee_df.sort_values("effective_hm_tpd", ascending=True).copy()
    labels = [f"{r['stage_name']}\n(OEE: {r['oee_pct']:.1f}%)" for _, r in plot_df.iterrows()]
    colors = ["#b91c1c" if r["effective_hm_tpd"] < VIABILITY_TARGET_TPD else "#1e4e79" for _, r in plot_df.iterrows()]

    y_pos = np.arange(len(plot_df))
    ax1.barh(y_pos, plot_df["effective_hm_tpd"], color=colors, height=0.62, edgecolor="white")
    ax1.axvline(VIABILITY_TARGET_TPD, color="#dc2626", linestyle="--", linewidth=1.8, label="19,000 tpd Viability Threshold")
    ax1.axvline(POST_REVIVAL_TARGET_TPD, color="#15803d", linestyle="-.", linewidth=1.6, label="19,400 tpd Post-Revival Target")

    for y, (_, r) in zip(y_pos, plot_df.iterrows()):
        val = r["effective_hm_tpd"]
        flag = "  [BOTTLENECK]" if r["line_id"] == "RMHP_BC4_HIGH" else ""
        ax1.text(val + 260, y, f"{val:,.0f} tpd{flag}", va="center", ha="left", fontsize=8.3,
                 fontweight="bold", color="#b91c1c" if flag else "#1e293b",
                 bbox=dict(boxstyle="round,pad=0.14", fc="white", ec="none", alpha=0.88) if flag else None)

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(labels, fontsize=8.4, fontweight="bold")
    ax1.set_xlabel("Effective Daily Capacity (Hot-Metal Equivalent tpd)", fontsize=10, fontweight="bold")
    ax1.set_xlim(0, plot_df["effective_hm_tpd"].max() * 1.28)
    ax1.set_title("A. RMHP & Plant Bottleneck Diagnostics\n(Effective Output vs. 19,000 tpd Threshold)", fontsize=11.5, fontweight="bold", pad=12)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, frameon=False, fontsize=8.5)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel 2: Optimized 7-Day x 3-Shift Maintenance Staffing Heatmap (Regular + PM Windows)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    shifts = ["S1", "S2", "S3"]
    shift_labels = ["Morning\n(S1 06–14)", "Afternoon\n(S2 14–22)", "Night\n(S3 22–06)"]

    piv_tot = roster_df.pivot(index="shift_code", columns="day", values="assigned_total").reindex(index=shifts, columns=days)
    piv_pm = roster_df.pivot(index="shift_code", columns="day", values="pm_window_flag").reindex(index=shifts, columns=days)
    piv_ot = roster_df.pivot(index="shift_code", columns="day", values="assigned_overtime").reindex(index=shifts, columns=days)

    annot_labels = np.empty_like(piv_tot, dtype=object)
    for i in range(len(shifts)):
        for j in range(len(days)):
            tot = int(piv_tot.iloc[i, j])
            ot = int(piv_ot.iloc[i, j])
            pm = int(piv_pm.iloc[i, j])
            tag = "\n[PM]" if pm else ""
            ot_tag = f"+{ot}OT" if ot > 0 else ""
            annot_labels[i, j] = f"{tot}{ot_tag}{tag}"

    sns.heatmap(
        piv_tot,
        annot=annot_labels,
        fmt="",
        cmap="YlGnBu",
        cbar_kws={"label": "Assigned Technicians / Shift"},
        linewidths=1.2,
        linecolor="white",
        ax=ax2,
        annot_kws={"fontsize": 9.5, "fontweight": "bold"},
        vmin=3,
        vmax=12,
    )
    ax2.set_yticklabels(shift_labels, rotation=0, fontsize=9.2, fontweight="bold")
    ax2.set_xticklabels(days, fontsize=9.5, fontweight="bold")
    ax2.set_xlabel("Day of Week", fontsize=10, fontweight="bold")
    ax2.set_ylabel("Shift Window", fontsize=10, fontweight="bold")
    ax2.set_title("B. Optimized 7-Day × 3-Shift Maintenance Roster\n([PM] = Locked BC-4 Preventive Maintenance Window)", fontsize=11.5, fontweight="bold", pad=12)

    pm_opt = strat_df.iloc[1]
    cap_opt = strat_df.iloc[2]
    foot = (
        f"Little's Law Buffer Check (BC-4 @ {littles['feed_rate_lambda_tph']:,.0f} tph): Current {littles['current_live_buffer_t']:,.0f} t ({littles['current_buffer_cover_hrs']:.1f}h) "
        f"vs. Safe Req {littles['required_buffer_safe_t']:,.0f} t ({littles['target_insulation_hrs']:.1f}h)  |  "
        f"PM+CBM 3-Yr ROI (assumes full uptime gain): {pm_opt['three_yr_roi_pct']:,.0f}% ({pm_opt['payback_months']:.1f} mo) vs. ₹65 Cr Bypass: {cap_opt['three_yr_roi_pct']:,.0f}% ({cap_opt['payback_months']:.1f} mo)"
    )
    fig.suptitle(
        "RINL Vizag Steel — Stage 3: Conveyor Reliability, OEE Bottleneck & Maintenance Shift MILP",
        fontsize=14,
        fontweight="bold",
        y=0.98,
    )
    fig.text(0.5, 0.012, foot, ha="center", fontsize=8.6, color="#333333",
             bbox=dict(boxstyle="round,pad=0.35", fc="#f1f5f9", ec="#94a3b8", lw=0.9))

    plt.tight_layout(rect=[0.0, 0.06, 1.0, 0.93])
    out_path = CHARTS_DIR / "03_conveyor_oee_and_shift_milp.png"
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)

    oee_raw = pd.read_csv(DATA_DIR / "conveyor_and_plant_oee.csv")
    shifts_df = pd.read_csv(DATA_DIR / "maintenance_shifts.csv")

    oee_df = compute_oee_diagnostics(oee_raw)
    littles = compute_littles_law_buffer(oee_df)
    strat_df = evaluate_strategic_options(oee_df)
    sens_df = compute_pm_cbm_sensitivity(oee_df)
    status, shift_metrics, roster_df = solve_maintenance_shift_milp(shifts_df)
    assert status == "Optimal", f"Stage 3 shift MILP did not reach Optimal: {status}"

    oee_df.to_csv(RESULTS_DIR / "stage3_oee_diagnostics.csv", index=False)
    strat_df.to_csv(RESULTS_DIR / "stage3_strategic_options.csv", index=False)
    sens_df.to_csv(RESULTS_DIR / "stage3_pm_cbm_sensitivity.csv", index=False)
    roster_df.to_csv(RESULTS_DIR / "stage3_shift_roster.csv", index=False)

    bc4_row = oee_df[oee_df["line_id"] == "RMHP_BC4_HIGH"].iloc[0]
    summary = {
        "stage": "Stage 3: Conveyor Reliability, OEE & Maintenance Shift MILP",
        "solver": "PuLP CBC",
        "solver_status": status,
        "viability_target_tpd": VIABILITY_TARGET_TPD,
        "bottleneck": {
            "line_id": str(bc4_row["line_id"]),
            "stage_name": str(bc4_row["stage_name"]),
            "availability_pct": round(float(bc4_row["availability_pct"]), 2),
            "performance_pct": round(float(bc4_row["performance_eff_pct"]), 2),
            "quality_pct": round(float(bc4_row["quality_yield_pct"]), 2),
            "oee_pct": round(float(bc4_row["oee_pct"]), 2),
            "effective_hm_tpd": round(float(bc4_row["effective_hm_tpd"]), 0),
            "shortfall_vs_19k_tpd": round(float(VIABILITY_TARGET_TPD - bc4_row["effective_hm_tpd"]), 0),
        },
        "littles_law_buffer": littles,
        "strategic_options": strat_df.to_dict(orient="records"),
        "pm_cbm_uptime_sensitivity": sens_df.to_dict(orient="records"),
        "maintenance_shift_milp": shift_metrics,
    }
    with open(RESULTS_DIR / "stage3_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    chart_path = plot_stage3_chart(oee_df, roster_df, littles, strat_df)

    pm_opt = strat_df.iloc[1]
    cap_opt = strat_df.iloc[2]
    print(f"[04_conveyor_oee_maintenance_milp] Status: {status}")
    print(f"  Bottleneck      : {bc4_row['stage_name']} | OEE={bc4_row['oee_pct']:.2f}% | Effective={bc4_row['effective_hm_tpd']:,.0f} tpd HM (Gap vs 19k: {bc4_row['gap_vs_19k_tpd']:+,.0f} tpd)")
    print(f"  Little's Law    : lambda={littles['feed_rate_lambda_tph']:,.1f} tph | Curr={littles['current_live_buffer_t']:,.0f} t ({littles['current_buffer_cover_hrs']:.2f} h) | Safe Req={littles['required_buffer_safe_t']:,.0f} t ({littles['target_insulation_hrs']:.2f} h)")
    print(f"  Option 2 PM+CBM : {pm_opt['system_hm_tpd']:,.0f} tpd | Net Benefit Rs {pm_opt['net_annual_benefit_cr_yr']:.1f} Cr/yr | 3-Yr ROI={pm_opt['three_yr_roi_pct']:,.1f}% | Payback={pm_opt['payback_months']:.1f} mo")
    print(f"  Option 3 Bypass : {cap_opt['system_hm_tpd']:,.0f} tpd | Net Benefit Rs {cap_opt['net_annual_benefit_cr_yr']:.1f} Cr/yr | 3-Yr ROI={cap_opt['three_yr_roi_pct']:,.1f}% | Payback={cap_opt['payback_months']:.1f} mo")
    print(f"  Shift MILP      : {shift_metrics['total_assigned_regular_shifts']} Reg + {shift_metrics['total_assigned_ot_shifts']} OT shifts | Weekly Cost Rs {shift_metrics['weekly_labor_cost_inr']:,.0f} (OT Share={shift_metrics['ot_share_pct']:.1f}%)")
    print(f"  Chart Saved     : {chart_path}")


if __name__ == "__main__":
    main()
