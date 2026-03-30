"""
02_blending_procurement_lp.py
-----------------------------
Stage 1: Multi-source Raw Material Blending & Procurement Continuous LP (PuLP / CBC)
- Target hot metal: 19,400 tonnes/day (post-revival ~94% utilization benchmark)
- Minimizes daily landed procurement + logistics cost (INR Crore/day)
- Enforces ore/coal mass balances, chemical quality bounds (Fe%, Ash%, S%, Moisture%),
  and supplier availability/contract caps.
- Extracts exact LP duals / shadow prices (constraint.pi) and evaluates annual value
  (INR Crore/year) of relaxing key limits.
- Compares optimal blend against a fixed historical naive procurement heuristic.
- Runs a 500-trial Monte Carlo sensitivity simulation stressing imported HCC price (+/-20%)
  and coal ash/moisture variance using exact LP recourse re-optimization (SciPy HiGHS).
- Outputs CSV/JSON results + high-resolution 300 DPI 2-panel chart.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd
import pulp
from scipy.optimize import linprog
import matplotlib.pyplot as plt
import seaborn as sns

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "outputs" / "results"
CHARTS_DIR = ROOT / "outputs" / "charts"

SEED = 42
DAYS_PER_YEAR = 365

# Operational Targets & Chemical Spec Bounds (calibrated BF burden specs)
HM_TARGET_TPD = 19400.0
ORE_BURDEN_TPD = 30900.0      # ~1.593 t iron ore / t HM
COAL_BURDEN_TPD = 13900.0     # ~0.716 t coking + PCI coal / t HM
MIN_ORE_FE_PCT = 63.0         # weighted avg Fe% across iron ore sources
MAX_COAL_ASH_PCT = 11.4       # weighted avg Ash% across coal sources
MAX_COAL_SULFUR_PCT = 0.56    # weighted avg Sulfur% across coal sources
MAX_TOTAL_MOISTURE_PCT = 6.0  # weighted avg Moisture% across total burden
MAX_ORE_SILICA_PCT = 3.8      # weighted avg SiO2% across iron ore sources


def solve_blending_lp_pulp(df: pd.DataFrame):
    """Build and solve the blending LP in PuLP (CBC) and extract primal & dual solutions."""
    ores = df[df["category"] == "iron_ore"]["material_id"].tolist()
    coals = df[df["category"] == "coal"]["material_id"].tolist()
    all_ids = df["material_id"].tolist()
    meta = df.set_index("material_id").to_dict("index")

    prob = pulp.LpProblem("Vizag_Steel_Raw_Material_Blending_LP", pulp.LpMinimize)

    x = {
        m: pulp.LpVariable(
            f"x_{m}",
            lowBound=0.0,
            cat="Continuous",
        )
        for m in all_ids
    }

    # Objective: Minimize daily raw material landed cost (INR/day)
    prob += (
        pulp.lpSum(meta[m]["landed_cost_inr_per_t"] * x[m] for m in all_ids),
        "Total_Daily_Cost_INR",
    )

    # Mass balance constraints
    c_ore_mass = pulp.lpSum(x[m] for m in ores) == ORE_BURDEN_TPD
    c_coal_mass = pulp.lpSum(x[m] for m in coals) == COAL_BURDEN_TPD
    prob += (c_ore_mass, "MassBalance_Ore_TPD")
    prob += (c_coal_mass, "MassBalance_Coal_TPD")

    # Chemical quality bounds (linearized: sum (attr_i - bound) * x_i >=/<= 0)
    prob += (
        pulp.lpSum((meta[m]["fe_pct"] - MIN_ORE_FE_PCT) * x[m] for m in ores) >= 0.0,
        "Quality_Ore_Fe_Min",
    )
    prob += (
        pulp.lpSum((meta[m]["silica_pct"] - MAX_ORE_SILICA_PCT) * x[m] for m in ores) <= 0.0,
        "Quality_Ore_Silica_Max",
    )
    prob += (
        pulp.lpSum((meta[m]["ash_pct"] - MAX_COAL_ASH_PCT) * x[m] for m in coals) <= 0.0,
        "Quality_Coal_Ash_Max",
    )
    prob += (
        pulp.lpSum((meta[m]["sulfur_pct"] - MAX_COAL_SULFUR_PCT) * x[m] for m in coals) <= 0.0,
        "Quality_Coal_Sulfur_Max",
    )
    prob += (
        pulp.lpSum((meta[m]["moisture_pct"] - MAX_TOTAL_MOISTURE_PCT) * x[m] for m in all_ids) <= 0.0,
        "Quality_Total_Moisture_Max",
    )

    # Explicit upper-cap constraints (named so CBC directly exposes constraint.pi duals)
    for m in all_ids:
        prob += (x[m] <= float(meta[m]["supply_cap_tpd"]), f"Cap_Max_{m}")
        if float(meta[m]["min_contract_tpd"]) > 0:
            prob += (x[m] >= float(meta[m]["min_contract_tpd"]), f"Cap_Min_{m}")

    solver = pulp.PULP_CBC_CMD(msg=False)
    status_code = prob.solve(solver)
    status = pulp.LpStatus[status_code]

    solution = {m: float(pulp.value(x[m])) for m in all_ids}
    duals = {name: float(c.pi) if c.pi is not None else 0.0 for name, c in prob.constraints.items()}
    slacks = {name: float(c.slack) if c.slack is not None else 0.0 for name, c in prob.constraints.items()}
    obj_inr_day = float(pulp.value(prob.objective))
    return status, obj_inr_day, solution, duals, slacks


def compute_blend_metrics(df: pd.DataFrame, mix: dict) -> dict:
    """Compute landed cost and weighted chemical specifications for any procurement mix."""
    meta = df.set_index("material_id").to_dict("index")
    ores = df[df["category"] == "iron_ore"]["material_id"].tolist()
    coals = df[df["category"] == "coal"]["material_id"].tolist()
    all_ids = df["material_id"].tolist()

    total_ore = sum(mix[m] for m in ores)
    total_coal = sum(mix[m] for m in coals)
    total_all = total_ore + total_coal
    daily_cost_inr = sum(mix[m] * meta[m]["landed_cost_inr_per_t"] for m in all_ids)

    return {
        "daily_cost_cr": daily_cost_inr / 1e7,
        "annual_cost_cr": (daily_cost_inr * DAYS_PER_YEAR) / 1e7,
        "cost_per_t_hm_inr": daily_cost_inr / HM_TARGET_TPD,
        "ore_cost_cr_day": sum(mix[m] * meta[m]["landed_cost_inr_per_t"] for m in ores) / 1e7,
        "coal_cost_cr_day": sum(mix[m] * meta[m]["landed_cost_inr_per_t"] for m in coals) / 1e7,
        "ore_fe_pct": sum(mix[m] * meta[m]["fe_pct"] for m in ores) / total_ore,
        "ore_silica_pct": sum(mix[m] * meta[m]["silica_pct"] for m in ores) / total_ore,
        "coal_ash_pct": sum(mix[m] * meta[m]["ash_pct"] for m in coals) / total_coal,
        "coal_sulfur_pct": sum(mix[m] * meta[m]["sulfur_pct"] for m in coals) / total_coal,
        "total_moisture_pct": sum(mix[m] * meta[m]["moisture_pct"] for m in all_ids) / total_all,
    }


def build_shadow_price_impacts(df: pd.DataFrame, duals: dict, base_annual_cr: float) -> pd.DataFrame:
    """Convert raw LP duals into business-interpretable annual INR Crore/year impact levers.

    Note: Linearized chemical constraint `sum (attr_i - L) x_i <= 0` has RHS derivative wrt L
    equal to `pi * sum(x_i)` (by Envelope Theorem / sensitivity wrt constraint matrix entry!).
    We also verify every single lever numerically via exact perturbed LP re-solves.
    """
    lever_specs = [
        {
            "lever": "Coal Ash Spec +0.5%",
            "category": "Quality Spec",
            "dual_key": "Quality_Coal_Ash_Max",
            "analytical_cr_yr": abs(duals["Quality_Coal_Ash_Max"]) * 0.5 * COAL_BURDEN_TPD * DAYS_PER_YEAR / 1e7,
            "patch": {"ash_tol": +0.5},
        },
        {
            "lever": "PCI Injection Cap +500 tpd",
            "category": "Process Cap",
            "dual_key": "Cap_Max_COAL_PCI",
            "analytical_cr_yr": -duals["Cap_Max_COAL_PCI"] * 500.0 * DAYS_PER_YEAR / 1e7,
            "patch": {"cap_COAL_PCI": +500.0},
        },
        {
            "lever": "Ore Fe% Min -0.5%",
            "category": "Quality Spec",
            "dual_key": "Quality_Ore_Fe_Min",
            "analytical_cr_yr": abs(duals["Quality_Ore_Fe_Min"]) * 0.5 * ORE_BURDEN_TPD * DAYS_PER_YEAR / 1e7,
            "patch": {"fe_tol": -0.5},
        },
        {
            "lever": "NMDC Ore Allocation +1,000 tpd",
            "category": "Supply Cap",
            "dual_key": "Cap_Max_ORE_NMDC_LF",
            "analytical_cr_yr": -duals["Cap_Max_ORE_NMDC_LF"] * 1000.0 * DAYS_PER_YEAR / 1e7,
            "patch": {"cap_ORE_NMDC_LF": +1000.0},
        },
        {
            "lever": "Coal Sulfur Spec +0.02%",
            "category": "Quality Spec",
            "dual_key": "Quality_Coal_Sulfur_Max",
            "analytical_cr_yr": abs(duals["Quality_Coal_Sulfur_Max"]) * 0.02 * COAL_BURDEN_TPD * DAYS_PER_YEAR / 1e7,
            "patch": {"sulfur_tol": +0.02},
        },
        {
            "lever": "Total Moisture Spec +0.5%",
            "category": "Quality Spec",
            "dual_key": "Quality_Total_Moisture_Max",
            "analytical_cr_yr": abs(duals["Quality_Total_Moisture_Max"]) * 0.5 * (ORE_BURDEN_TPD + COAL_BURDEN_TPD) * DAYS_PER_YEAR / 1e7,
            "patch": {"moist_tol": +0.5},
        },
    ]

    # Exact verification using SciPy HiGHS
    rows = []
    for spec in lever_specs:
        p = spec["patch"]
        new_annual_cr = solve_fast_lp(
            df,
            fe_min=MIN_ORE_FE_PCT + p.get("fe_tol", 0.0),
            ash_max=MAX_COAL_ASH_PCT + p.get("ash_tol", 0.0),
            sulfur_max=MAX_COAL_SULFUR_PCT + p.get("sulfur_tol", 0.0),
            moist_max=MAX_TOTAL_MOISTURE_PCT + p.get("moist_tol", 0.0),
            cap_overrides={
                "ORE_NMDC_LF": p.get("cap_ORE_NMDC_LF", 0.0),
                "COAL_PCI": p.get("cap_COAL_PCI", 0.0),
            },
        )
        exact_saving_cr_yr = base_annual_cr - new_annual_cr if new_annual_cr is not None else 0.0
        rows.append(
            {
                "lever": spec["lever"],
                "category": spec["category"],
                "constraint_name": spec["dual_key"],
                "raw_dual_pi_inr": round(duals[spec["dual_key"]], 4),
                "dual_implied_saving_cr_yr": round(spec["analytical_cr_yr"], 2),
                "exact_re_solve_saving_cr_yr": round(exact_saving_cr_yr, 2),
            }
        )
    return pd.DataFrame(rows).sort_values("exact_re_solve_saving_cr_yr", ascending=False).reset_index(drop=True)


def solve_fast_lp(
    df: pd.DataFrame,
    cost_override: np.ndarray | None = None,
    ash_override: np.ndarray | None = None,
    moist_override: np.ndarray | None = None,
    fe_min: float = MIN_ORE_FE_PCT,
    ash_max: float = MAX_COAL_ASH_PCT,
    sulfur_max: float = MAX_COAL_SULFUR_PCT,
    moist_max: float = MAX_TOTAL_MOISTURE_PCT,
    cap_overrides: dict | None = None,
) -> float | None:
    """Fast HiGHS LP solver returning annual cost in INR Crore/year (for Monte Carlo & verification)."""
    ids = df["material_id"].tolist()
    n = len(ids)
    is_ore = (df["category"] == "iron_ore").to_numpy(dtype=float)
    is_coal = (df["category"] == "coal").to_numpy(dtype=float)

    c = df["landed_cost_inr_per_t"].to_numpy(dtype=float) if cost_override is None else cost_override
    fe = df["fe_pct"].to_numpy(dtype=float)
    sio2 = df["silica_pct"].to_numpy(dtype=float)
    ash = df["ash_pct"].to_numpy(dtype=float) if ash_override is None else ash_override
    sulf = df["sulfur_pct"].to_numpy(dtype=float)
    moist = df["moisture_pct"].to_numpy(dtype=float) if moist_override is None else moist_override

    A_eq = np.vstack([is_ore, is_coal])
    b_eq = np.array([ORE_BURDEN_TPD, COAL_BURDEN_TPD])

    A_ub = np.vstack([
        -is_ore * (fe - fe_min),
        is_ore * (sio2 - MAX_ORE_SILICA_PCT),
        is_coal * (ash - ash_max),
        is_coal * (sulf - sulfur_max),
        moist - moist_max,
    ])
    b_ub = np.zeros(5)

    bounds = []
    for idx, row in df.iterrows():
        lb = float(row["min_contract_tpd"])
        ub = float(row["supply_cap_tpd"])
        if cap_overrides and row["material_id"] in cap_overrides:
            ub += cap_overrides[row["material_id"]]
        bounds.append((lb, ub))

    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        return None
    return float(res.fun * DAYS_PER_YEAR / 1e7)


def run_monte_carlo(df: pd.DataFrame, naive_mix: dict, n_trials: int = 500) -> tuple[pd.DataFrame, dict]:
    """500-trial Monte Carlo stressing imported HCC price (+/-20%) & coal ash/moisture variance."""
    rng = np.random.default_rng(SEED)
    base_costs = df["landed_cost_inr_per_t"].to_numpy(dtype=float)
    base_ash = df["ash_pct"].to_numpy(dtype=float)
    base_moist = df["moisture_pct"].to_numpy(dtype=float)
    ids = df["material_id"].tolist()
    hcc_idx = ids.index("COAL_AUS_HCC")
    dom_idx = ids.index("COAL_DOM_WASH")
    pci_idx = ids.index("COAL_PCI")

    naive_vec = np.array([naive_mix[m] for m in ids], dtype=float)
    records = []
    infeasible = 0

    for t in range(n_trials):
        hcc_shock = rng.uniform(-0.20, 0.20)          # +/-20% seaborne coking coal price swing
        ash_shock_aus = rng.normal(0.0, 0.35)         # ash quality drift
        ash_shock_dom = rng.normal(0.0, 0.65)
        moist_shock = rng.normal(0.0, 0.45)

        sim_costs = base_costs.copy()
        sim_costs[hcc_idx] *= (1.0 + hcc_shock)

        sim_ash = base_ash.copy()
        sim_ash[hcc_idx] = np.clip(sim_ash[hcc_idx] + ash_shock_aus, 8.2, 11.2)
        sim_ash[dom_idx] = np.clip(sim_ash[dom_idx] + ash_shock_dom, 14.5, 19.0)
        sim_ash[pci_idx] = np.clip(sim_ash[pci_idx] + rng.normal(0.0, 0.25), 9.5, 12.0)

        sim_moist = base_moist.copy()
        sim_moist[[hcc_idx, dom_idx, pci_idx]] = np.clip(
            sim_moist[[hcc_idx, dom_idx, pci_idx]] + moist_shock, 6.0, 12.0
        )

        opt_annual = solve_fast_lp(df, cost_override=sim_costs, ash_override=sim_ash, moist_override=sim_moist)
        naive_annual = float(np.dot(naive_vec, sim_costs) * DAYS_PER_YEAR / 1e7)

        if opt_annual is None:
            infeasible += 1
            continue

        records.append(
            {
                "trial": t + 1,
                "hcc_price_shock_pct": hcc_shock * 100.0,
                "aus_hcc_ash_pct": sim_ash[hcc_idx],
                "dom_coal_ash_pct": sim_ash[dom_idx],
                "opt_annual_cost_cr": opt_annual,
                "naive_annual_cost_cr": naive_annual,
                "savings_cr_yr": naive_annual - opt_annual,
            }
        )

    mc_df = pd.DataFrame(records)
    summary = {
        "trials_requested": n_trials,
        "trials_feasible": len(mc_df),
        "trials_infeasible": infeasible,
        "opt_p50_cr_yr": round(float(np.percentile(mc_df["opt_annual_cost_cr"], 50)), 2),
        "opt_p95_cr_yr": round(float(np.percentile(mc_df["opt_annual_cost_cr"], 95)), 2),
        "opt_cost_at_risk_p95_minus_p50_cr": round(
            float(np.percentile(mc_df["opt_annual_cost_cr"], 95) - np.percentile(mc_df["opt_annual_cost_cr"], 50)), 2
        ),
        "naive_p50_cr_yr": round(float(np.percentile(mc_df["naive_annual_cost_cr"], 50)), 2),
        "naive_p95_cr_yr": round(float(np.percentile(mc_df["naive_annual_cost_cr"], 95)), 2),
        "mean_savings_cr_yr": round(float(mc_df["savings_cr_yr"].mean()), 2),
    }
    return mc_df, summary


def plot_stage1_chart(
    df: pd.DataFrame,
    naive_mix: dict,
    opt_mix: dict,
    naive_metrics: dict,
    opt_metrics: dict,
    shadow_df: pd.DataFrame,
    mc_summary: dict,
) -> Path:
    """2-panel 300 DPI executive chart: Naive vs Optimal Cost Breakdown + Shadow Price Tornado."""
    sns.set_theme(style="whitegrid", context="notebook")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 6.4), gridspec_kw={"width_ratios": [1.05, 1.15]})
    fig.patch.set_facecolor("white")

    # Panel 1: Stacked daily cost breakdown (INR Crore/day)
    labels = ["Naive Historical\nMix", "Optimal LP\nBlend"]
    x_pos = np.arange(len(labels))
    meta = df.set_index("material_id").to_dict("index")
    order = ["ORE_NMDC_LF", "ORE_PVT_REG", "ORE_PELLET", "COAL_AUS_HCC", "COAL_DOM_WASH", "COAL_PCI"]
    colors = ["#1f4e79", "#4f81bd", "#9dc3e6", "#9e2a2b", "#e09f3e", "#386641"]
    short_names = [
        "NMDC Ore",
        "Private Ore",
        "Pellet Feed",
        "Aus HCC Coal",
        "Dom Washed Coal",
        "PCI Coal",
    ]

    bottom = np.zeros(2)
    for m, col, sname in zip(order, colors, short_names):
        vals = np.array([
            naive_mix[m] * meta[m]["landed_cost_inr_per_t"] / 1e7,
            opt_mix[m] * meta[m]["landed_cost_inr_per_t"] / 1e7,
        ])
        bars = ax1.bar(x_pos, vals, width=0.52, bottom=bottom, color=col, edgecolor="white", linewidth=0.8, label=sname)
        for i, v in enumerate(vals):
            if v >= 2.2:
                ax1.text(x_pos[i], bottom[i] + v / 2, f"₹{v:.1f} Cr", ha="center", va="center", color="white", fontsize=8.5, fontweight="bold")
        bottom += vals

    savings_day = naive_metrics["daily_cost_cr"] - opt_metrics["daily_cost_cr"]
    savings_yr = naive_metrics["annual_cost_cr"] - opt_metrics["annual_cost_cr"]
    pct_save = (savings_day / naive_metrics["daily_cost_cr"]) * 100.0

    for i, tot in enumerate([naive_metrics["daily_cost_cr"], opt_metrics["daily_cost_cr"]]):
        ax1.text(x_pos[i], tot + 0.7, f"Total: ₹{tot:.2f} Cr/day\n(₹{tot*365:,.0f} Cr/yr)", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color="#1a1a1a")

    ax1.annotate(
        f"Saves ₹{savings_day:.2f} Cr/day\n(₹{savings_yr:,.0f} Cr/yr | -{pct_save:.2f}%)",
        xy=(1.0, opt_metrics["daily_cost_cr"] + 6.4),
        xytext=(0.5, max(bottom) + 9.4),
        ha="center",
        fontsize=9,
        fontweight="bold",
        color="#1b5e20",
        bbox=dict(boxstyle="round,pad=0.35", fc="#e8f5e9", ec="#2e7d32", lw=1.1),
        arrowprops=dict(arrowstyle="->", color="#2e7d32", lw=1.3),
    )

    ax1.set_xticks(x_pos)
    ax1.set_xticklabels(labels, fontsize=10, fontweight="bold")
    ax1.set_ylabel("Daily Raw Material Landed Cost (₹ Crore/day)", fontsize=10, fontweight="bold")
    ax1.set_ylim(0, max(bottom) * 1.36)
    ax1.set_title("A. Naive vs. LP Optimal Cost Breakdown\n(Target: 19,400 tpd Hot Metal)", fontsize=11.5, fontweight="bold", pad=12)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3, frameon=False, fontsize=8.5)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel 2: Shadow Price / Dual Lever Annual Impact Tornado (Horizontal Bar)
    sdf = shadow_df.sort_values("exact_re_solve_saving_cr_yr", ascending=True).copy()
    cat_colors = {"Quality Spec": "#006d77", "Process Cap": "#e07a5f", "Supply Cap": "#3d405b"}
    bar_colors = [cat_colors[c] for c in sdf["category"]]

    y_pos = np.arange(len(sdf))
    bars = ax2.barh(y_pos, sdf["exact_re_solve_saving_cr_yr"], color=bar_colors, height=0.58, edgecolor="white")

    max_val = max(sdf["exact_re_solve_saving_cr_yr"].max(), 1.0)
    for y, val in zip(y_pos, sdf["exact_re_solve_saving_cr_yr"]):
        txt = f"₹{val:,.1f} Cr/yr" if val >= 0.1 else "Non-binding (₹0.0)"
        ax2.text(val + max_val * 0.02, y, txt, va="center", ha="left", fontsize=9, fontweight="bold", color="#222222")

    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(sdf["lever"], fontsize=9.5, fontweight="bold")
    ax2.set_xlabel("Annualized Cost Savings from Relaxation (₹ Crore/year)", fontsize=10, fontweight="bold")
    ax2.set_xlim(0, max_val * 1.32)
    ax2.set_title("B. LP Shadow Price Impact Levers\n(Verified Exact Re-Solve Values)", fontsize=11.5, fontweight="bold", pad=12)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    # Custom legend for Panel 2
    from matplotlib.patches import Patch
    legend_handles = [Patch(facecolor=v, label=k) for k, v in cat_colors.items()]
    ax2.legend(handles=legend_handles, loc="lower right", frameon=True, facecolor="#f8f9fa", fontsize=8.5)

    # Monte Carlo annotation badge
    mc_note = (
        f"500-Trial Monte Carlo (HCC Price ±20% & Ash/Moist Noise):\n"
        f"LP P50: ₹{mc_summary['opt_p50_cr_yr']:,.0f} Cr/yr | P95: ₹{mc_summary['opt_p95_cr_yr']:,.0f} Cr/yr "
        f"(CaR95: +₹{mc_summary['opt_cost_at_risk_p95_minus_p50_cr']:,.0f} Cr/yr)"
    )
    fig.suptitle(
        "RINL Vizag Steel — Stage 1: Raw Material Blending LP & Sensitivity Analysis",
        fontsize=14,
        fontweight="bold",
        y=0.98,
    )
    fig.text(0.5, 0.012, mc_note, ha="center", fontsize=9, color="#333333",
             bbox=dict(boxstyle="round,pad=0.35", fc="#f1f5f9", ec="#94a3b8", lw=0.9))

    plt.tight_layout(rect=[0.0, 0.06, 1.0, 0.93])
    out_path = CHARTS_DIR / "01_blending_lp_and_sensitivity.png"
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(DATA_DIR / "raw_materials.csv")

    # Naive baseline mix (fixed historical shares)
    naive_mix = {}
    for _, row in df.iterrows():
        cat_total = ORE_BURDEN_TPD if row["category"] == "iron_ore" else COAL_BURDEN_TPD
        naive_mix[row["material_id"]] = cat_total * (row["naive_share_pct"] / 100.0)

    # Optimal LP via PuLP CBC
    status, obj_inr_day, opt_mix, duals, slacks = solve_blending_lp_pulp(df)
    assert status == "Optimal", f"Stage 1 LP did not solve to Optimal: {status}"

    naive_metrics = compute_blend_metrics(df, naive_mix)
    opt_metrics = compute_blend_metrics(df, opt_mix)
    shadow_df = build_shadow_price_impacts(df, duals, opt_metrics["annual_cost_cr"])
    mc_df, mc_summary = run_monte_carlo(df, naive_mix, n_trials=500)

    # Save detailed mix comparison CSV
    mix_rows = []
    for _, row in df.iterrows():
        m = row["material_id"]
        mix_rows.append(
            {
                "material_id": m,
                "material_name": row["material_name"],
                "category": row["category"],
                "landed_cost_inr_per_t": row["landed_cost_inr_per_t"],
                "supply_cap_tpd": row["supply_cap_tpd"],
                "naive_tpd": round(naive_mix[m], 1),
                "optimal_tpd": round(opt_mix[m], 1),
                "delta_tpd": round(opt_mix[m] - naive_mix[m], 1),
                "cap_util_pct": round(100.0 * opt_mix[m] / row["supply_cap_tpd"], 1),
                "naive_cost_cr_day": round(naive_mix[m] * row["landed_cost_inr_per_t"] / 1e7, 3),
                "optimal_cost_cr_day": round(opt_mix[m] * row["landed_cost_inr_per_t"] / 1e7, 3),
            }
        )
    mix_df = pd.DataFrame(mix_rows)
    mix_df.to_csv(RESULTS_DIR / "stage1_blending_mix.csv", index=False)
    shadow_df.to_csv(RESULTS_DIR / "stage1_shadow_prices.csv", index=False)
    mc_df.to_csv(RESULTS_DIR / "stage1_monte_carlo_500.csv", index=False)

    savings_cr_yr = naive_metrics["annual_cost_cr"] - opt_metrics["annual_cost_cr"]
    savings_pct = 100.0 * savings_cr_yr / naive_metrics["annual_cost_cr"]

    summary = {
        "stage": "Stage 1: Raw Material Blending & Procurement LP",
        "solver": "PuLP CBC (Exact Duals) + SciPy HiGHS (Monte Carlo Recourse)",
        "solver_status": status,
        "hm_target_tpd": HM_TARGET_TPD,
        "ore_burden_tpd": ORE_BURDEN_TPD,
        "coal_burden_tpd": COAL_BURDEN_TPD,
        "naive_metrics": {k: round(v, 3) for k, v in naive_metrics.items()},
        "optimal_metrics": {k: round(v, 3) for k, v in opt_metrics.items()},
        "savings_cr_day": round(naive_metrics["daily_cost_cr"] - opt_metrics["daily_cost_cr"], 3),
        "savings_cr_yr": round(savings_cr_yr, 2),
        "savings_pct": round(savings_pct, 2),
        "savings_inr_per_t_hm": round(naive_metrics["cost_per_t_hm_inr"] - opt_metrics["cost_per_t_hm_inr"], 1),
        "raw_duals": {k: round(v, 4) for k, v in duals.items()},
        "slacks": {k: round(v, 2) for k, v in slacks.items()},
        "monte_carlo": mc_summary,
    }
    with open(RESULTS_DIR / "stage1_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    chart_path = plot_stage1_chart(df, naive_mix, opt_mix, naive_metrics, opt_metrics, shadow_df, mc_summary)

    print(f"[02_blending_procurement_lp] Status: {status}")
    print(f"  Naive Cost   : Rs {naive_metrics['daily_cost_cr']:.2f} Cr/day (Rs {naive_metrics['annual_cost_cr']:,.1f} Cr/yr | Rs {naive_metrics['cost_per_t_hm_inr']:,.0f}/t HM)")
    print(f"  Optimal Cost : Rs {opt_metrics['daily_cost_cr']:.2f} Cr/day (Rs {opt_metrics['annual_cost_cr']:,.1f} Cr/yr | Rs {opt_metrics['cost_per_t_hm_inr']:,.0f}/t HM)")
    print(f"  Annual Saving: Rs {savings_cr_yr:,.2f} Cr/yr ({savings_pct:.2f}% | Rs {summary['savings_inr_per_t_hm']:,.1f}/t HM)")
    print(f"  Blend Specs  : Fe={opt_metrics['ore_fe_pct']:.2f}% | SiO2={opt_metrics['ore_silica_pct']:.2f}% | Ash={opt_metrics['coal_ash_pct']:.2f}% | S={opt_metrics['coal_sulfur_pct']:.3f}% | Moist={opt_metrics['total_moisture_pct']:.2f}%")
    print(f"  MC 500 Trials: Feasible={mc_summary['trials_feasible']}/500 | P50=Rs {mc_summary['opt_p50_cr_yr']:,.1f} Cr/yr | P95=Rs {mc_summary['opt_p95_cr_yr']:,.1f} Cr/yr")
    print(f"  Chart Saved  : {chart_path}")


if __name__ == "__main__":
    main()
