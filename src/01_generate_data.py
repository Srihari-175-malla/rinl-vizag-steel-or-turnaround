"""
01_generate_data.py
-------------------
Deterministic seeded data generator (seed=42) for the RINL Visakhapatnam Steel Plant
(Vizag Steel) Operations Research & Industrial Engineering turnaround case study.

NOTE: All operational figures are SIMULATED benchmarks calibrated to publicly
reported RINL plant characteristics (7.3 MTPA liquid steel capacity, 3 Blast Furnaces,
no captive iron ore mines, long-products portfolio, Visakhapatnam coastal plant).
"""

from pathlib import Path
import numpy as np
import pandas as pd

SEED = 42
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def build_raw_materials(rng: np.random.Generator) -> pd.DataFrame:
    """6 major raw material sources (3 iron ore + 3 coking/PCI coal).

    Landed costs are in INR/tonne delivered at Vizag Steel RMHP yard.
    Minor seeded jitter simulates realistic quarterly contract/freight variation
    around calibrated public benchmarks.
    """
    rows = [
        {
            "material_id": "ORE_NMDC_LF",
            "material_name": "NMDC Bailadila Lump & Fines",
            "category": "iron_ore",
            "origin_type": "Domestic Rail (Captive-Adjacent PSU)",
            "landed_cost_inr_per_t": round(4850 + rng.normal(0, 25), 0),
            "supply_cap_tpd": 17500,
            "min_contract_tpd": 6000,
            "fe_pct": 64.0,
            "ash_pct": 1.2,
            "sulfur_pct": 0.03,
            "silica_pct": 2.6,
            "moisture_pct": 4.5,
            "naive_share_pct": 48.0,  # % of iron ore category
            "notes": "Primary high-grade PSU ore; rail rake quota caps supply at 17,500 tpd",
        },
        {
            "material_id": "ORE_PVT_REG",
            "material_name": "Private Regional Iron Ore",
            "category": "iron_ore",
            "origin_type": "Domestic Private Supplier",
            "landed_cost_inr_per_t": round(4280 + rng.normal(0, 30), 0),
            "supply_cap_tpd": 16000,
            "min_contract_tpd": 0,
            "fe_pct": 60.2,
            "ash_pct": 2.1,
            "sulfur_pct": 0.07,
            "silica_pct": 5.4,
            "moisture_pct": 6.4,
            "naive_share_pct": 26.0,
            "notes": "Lower landed cost but higher silica, moisture, and lower Fe% burden efficiency",
        },
        {
            "material_id": "ORE_PELLET",
            "material_name": "Merchant Pellet Feed",
            "category": "iron_ore",
            "origin_type": "Domestic Pellet Plant (Coastal/Odisha)",
            "landed_cost_inr_per_t": round(6480 + rng.normal(0, 35), 0),
            "supply_cap_tpd": 11500,
            "min_contract_tpd": 2000,
            "fe_pct": 65.4,
            "ash_pct": 0.9,
            "sulfur_pct": 0.02,
            "silica_pct": 2.3,
            "moisture_pct": 2.1,
            "naive_share_pct": 26.0,
            "notes": "Premium Fe% and low moisture; improves BF permeability and reduces coke rate",
        },
        {
            "material_id": "COAL_AUS_HCC",
            "material_name": "Imported Australian HCC",
            "category": "coal",
            "origin_type": "Imported Seaborne (Gangavaram/Vizag Port)",
            "landed_cost_inr_per_t": round(21400 + rng.normal(0, 120), 0),
            "supply_cap_tpd": 10500,
            "min_contract_tpd": 4500,
            "fe_pct": 0.0,
            "ash_pct": 9.4,
            "sulfur_pct": 0.54,
            "silica_pct": 5.0,
            "moisture_pct": 8.2,
            "naive_share_pct": 68.0,  # % of coal category
            "notes": "Low-ash prime hard coking coal; high FX & seaborne spot price exposure",
        },
        {
            "material_id": "COAL_DOM_WASH",
            "material_name": "Domestic Washed Coking Coal",
            "category": "coal",
            "origin_type": "Domestic Coal India / Washery",
            "landed_cost_inr_per_t": round(11200 + rng.normal(0, 80), 0),
            "supply_cap_tpd": 7200,
            "min_contract_tpd": 1500,
            "fe_pct": 0.0,
            "ash_pct": 16.8,
            "sulfur_pct": 0.66,
            "silica_pct": 9.6,
            "moisture_pct": 9.6,
            "naive_share_pct": 18.0,
            "notes": "Cost-effective domestic blend coal; elevated ash & moisture constrain share",
        },
        {
            "material_id": "COAL_PCI",
            "material_name": "Pulverized Coal Injection (PCI)",
            "category": "coal",
            "origin_type": "Imported Low-Vol PCI Blend",
            "landed_cost_inr_per_t": round(14900 + rng.normal(0, 95), 0),
            "supply_cap_tpd": 3600,
            "min_contract_tpd": 1200,
            "fe_pct": 0.0,
            "ash_pct": 10.6,
            "sulfur_pct": 0.44,
            "silica_pct": 5.7,
            "moisture_pct": 7.4,
            "naive_share_pct": 14.0,
            "notes": "Injected at BF tuyeres to replace costly coke; capped by raceway aerodynamics",
        },
    ]
    return pd.DataFrame(rows)


def build_mill_products_demand(rng: np.random.Generator) -> pd.DataFrame:
    """4 finished long-product families with 4-week customer demand waves."""
    base_rows = [
        {
            "product_id": "REB",
            "product_name": "Rebars (TMT)",
            "margin_inr_per_t": 6850,
            "rolling_hrs_per_t": 0.0052,
            "yield_factor": 0.945,
            "setup_cost_inr": 2800000,   # Rs 28 Lakh per campaign changeover
            "setup_hours": 14.0,
            "holding_cost_inr_per_t_wk": 215,
            "initial_inventory_t": 4500,
            "min_ending_inv_t": 2000,
            "demand_w1_t": 34000,
            "demand_w2_t": 36500,
            "demand_w3_t": 31000,
            "demand_w4_t": 37000,
        },
        {
            "product_id": "WRD",
            "product_name": "Wire Rods",
            "margin_inr_per_t": 7650,
            "rolling_hrs_per_t": 0.0061,
            "yield_factor": 0.935,
            "setup_cost_inr": 3600000,   # Rs 36 Lakh
            "setup_hours": 18.0,
            "holding_cost_inr_per_t_wk": 240,
            "initial_inventory_t": 3200,
            "min_ending_inv_t": 1500,
            "demand_w1_t": 24000,
            "demand_w2_t": 20500,
            "demand_w3_t": 27500,
            "demand_w4_t": 22500,
        },
        {
            "product_id": "STR",
            "product_name": "Structurals",
            "margin_inr_per_t": 8950,
            "rolling_hrs_per_t": 0.0074,
            "yield_factor": 0.925,
            "setup_cost_inr": 5400000,   # Rs 54 Lakh
            "setup_hours": 26.0,
            "holding_cost_inr_per_t_wk": 285,
            "initial_inventory_t": 2800,
            "min_ending_inv_t": 1200,
            "demand_w1_t": 18500,
            "demand_w2_t": 24500,
            "demand_w3_t": 16000,
            "demand_w4_t": 21000,
        },
        {
            "product_id": "SPB",
            "product_name": "Special Bars",
            "margin_inr_per_t": 11500,
            "rolling_hrs_per_t": 0.0094,
            "yield_factor": 0.905,
            "setup_cost_inr": 7900000,   # Rs 79 Lakh
            "setup_hours": 34.0,
            "holding_cost_inr_per_t_wk": 345,
            "initial_inventory_t": 1800,
            "min_ending_inv_t": 1000,
            "demand_w1_t": 11500,
            "demand_w2_t": 14500,
            "demand_w3_t": 16500,
            "demand_w4_t": 12500,
        },
    ]
    # Add tiny seeded noise to margins for deterministic calibration
    for r in base_rows:
        r["margin_inr_per_t"] = int(round(r["margin_inr_per_t"] + rng.normal(0, 40), -1))
    return pd.DataFrame(base_rows)


def build_conveyor_and_plant_oee() -> pd.DataFrame:
    """Major RMHP conveyor lines and downstream plant stages for OEE bottleneck analysis.

    RMHP_BC4_BF_Highline is intentionally calibrated as the binding constraint dragging
    effective Blast Furnace feed below the 19,000 tpd hot-metal viability threshold.
    """
    rows = [
        {
            "line_id": "RMHP_BC1_TIP",
            "stage_name": "BC-1 Wagon Tippler Feed",
            "stage_type": "RMHP Conveyor",
            "is_bf_feed_conveyor": True,
            "rated_tph": 2600,
            "hm_equiv_factor": 0.435,  # tonnes HM supported per tonne ore/burden handled
            "planned_hrs_per_day": 23.0,
            "unplanned_dt_hrs_day": 1.35,
            "changeover_hrs_day": 0.55,
            "mtbf_hrs": 38.0,
            "mttr_hrs": 2.4,
            "performance_eff_pct": 94.5,
            "quality_yield_pct": 99.1,
            "defect_rework_pct": 0.9,
            "wip_buffer_t": 18500,
            "wip_buffer_cap_t": 24000,
        },
        {
            "line_id": "RMHP_BC2_REC",
            "stage_name": "BC-2 Blending Yard Reclaim",
            "stage_type": "RMHP Conveyor",
            "is_bf_feed_conveyor": True,
            "rated_tph": 2450,
            "hm_equiv_factor": 0.435,
            "planned_hrs_per_day": 23.0,
            "unplanned_dt_hrs_day": 1.85,
            "changeover_hrs_day": 0.65,
            "mtbf_hrs": 29.0,
            "mttr_hrs": 2.6,
            "performance_eff_pct": 93.0,
            "quality_yield_pct": 98.8,
            "defect_rework_pct": 1.2,
            "wip_buffer_t": 14000,
            "wip_buffer_cap_t": 22000,
        },
        {
            "line_id": "RMHP_BC3_COAL",
            "stage_name": "BC-3 Coal to Coke Ovens",
            "stage_type": "RMHP Conveyor",
            "is_bf_feed_conveyor": False,
            "rated_tph": 1050,
            "hm_equiv_factor": 1.380,
            "planned_hrs_per_day": 22.5,
            "unplanned_dt_hrs_day": 1.50,
            "changeover_hrs_day": 0.50,
            "mtbf_hrs": 34.0,
            "mttr_hrs": 2.5,
            "performance_eff_pct": 93.5,
            "quality_yield_pct": 99.0,
            "defect_rework_pct": 1.0,
            "wip_buffer_t": 9500,
            "wip_buffer_cap_t": 14000,
        },
        {
            "line_id": "RMHP_BC4_HIGH",
            "stage_name": "BC-4 BF Highline Feed",
            "stage_type": "RMHP Conveyor",
            "is_bf_feed_conveyor": True,
            "rated_tph": 2500,
            "hm_equiv_factor": 0.435,
            "planned_hrs_per_day": 23.0,
            "unplanned_dt_hrs_day": 3.45,
            "changeover_hrs_day": 0.90,
            "mtbf_hrs": 16.5,
            "mttr_hrs": 4.2,
            "performance_eff_pct": 89.2,
            "quality_yield_pct": 97.6,
            "defect_rework_pct": 2.4,
            "wip_buffer_t": 3400,    # Severe shortfall vs Little's Law requirement!
            "wip_buffer_cap_t": 12000,
        },
        {
            "line_id": "SINTER_SP1_2",
            "stage_name": "Sinter Plant SP-1 & SP-2",
            "stage_type": "Agglomeration",
            "is_bf_feed_conveyor": False,
            "rated_tph": 1520,
            "hm_equiv_factor": 0.740,
            "planned_hrs_per_day": 23.2,
            "unplanned_dt_hrs_day": 1.20,
            "changeover_hrs_day": 0.45,
            "mtbf_hrs": 52.0,
            "mttr_hrs": 2.9,
            "performance_eff_pct": 94.0,
            "quality_yield_pct": 96.4,
            "defect_rework_pct": 3.6,
            "wip_buffer_t": 11500,
            "wip_buffer_cap_t": 16000,
        },
        {
            "line_id": "BF_1_TO_3",
            "stage_name": "Blast Furnaces 1-3 (Hot Metal)",
            "stage_type": "Ironmaking",
            "is_bf_feed_conveyor": False,
            "rated_tph": 960,
            "hm_equiv_factor": 1.000,
            "planned_hrs_per_day": 23.5,
            "unplanned_dt_hrs_day": 0.95,
            "changeover_hrs_day": 0.35,
            "mtbf_hrs": 78.0,
            "mttr_hrs": 3.3,
            "performance_eff_pct": 95.8,
            "quality_yield_pct": 98.4,
            "defect_rework_pct": 1.6,
            "wip_buffer_t": 2200,
            "wip_buffer_cap_t": 3500,
        },
        {
            "line_id": "SMS_1_2",
            "stage_name": "Steel Melt Shop (LD + Casters)",
            "stage_type": "Steelmaking",
            "is_bf_feed_conveyor": False,
            "rated_tph": 1140,
            "hm_equiv_factor": 0.920,
            "planned_hrs_per_day": 23.0,
            "unplanned_dt_hrs_day": 1.15,
            "changeover_hrs_day": 0.85,
            "mtbf_hrs": 44.0,
            "mttr_hrs": 2.6,
            "performance_eff_pct": 94.2,
            "quality_yield_pct": 97.2,
            "defect_rework_pct": 2.8,
            "wip_buffer_t": 14500,
            "wip_buffer_cap_t": 24000,
        },
        {
            "line_id": "ROLL_MILLS",
            "stage_name": "Rolling Mills (4-Mill Complex)",
            "stage_type": "Finishing",
            "is_bf_feed_conveyor": False,
            "rated_tph": 1180,
            "hm_equiv_factor": 0.960,
            "planned_hrs_per_day": 22.0,
            "unplanned_dt_hrs_day": 1.10,
            "changeover_hrs_day": 1.25,
            "mtbf_hrs": 40.0,
            "mttr_hrs": 2.2,
            "performance_eff_pct": 93.4,
            "quality_yield_pct": 96.5,
            "defect_rework_pct": 3.5,
            "wip_buffer_t": 26000,
            "wip_buffer_cap_t": 42000,
        },
    ]
    return pd.DataFrame(rows)


def build_maintenance_shifts() -> pd.DataFrame:
    """7-day x 3-shift maintenance crew requirements and wage parameters.

    Includes locked-in Preventive Maintenance (PM) windows for the bottleneck
    conveyor RMHP_BC4_HIGH (Tue S1, Thu S1, Sun S2).
    """
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    shifts = [
        ("S1", "Morning (06:00-14:00)", 1850, 2775, 0),
        ("S2", "Afternoon (14:00-22:00)", 1850, 2775, 120),
        ("S3", "Night (22:00-06:00)", 1850, 2775, 420),
    ]
    pm_windows = {
        ("Tue", "S1"): (4, 3.0, "BC-4 Idler & Belt Tracking PM"),
        ("Thu", "S1"): (4, 3.5, "BC-4 Hot Splice Inspection & Tensioning"),
        ("Sun", "S2"): (5, 4.0, "BC-4 Chute Liner & Drive Gearbox PM"),
    }

    rows = []
    for d_idx, day in enumerate(days):
        for s_idx, (s_code, s_label, reg_wage, ot_wage, night_diff) in enumerate(shifts):
            base_req = 7 if s_code == "S1" else (6 if s_code == "S2" else 5)
            if day in ("Sat", "Sun") and s_code == "S3":
                base_req = 4
            pm_info = pm_windows.get((day, s_code), (0, 0.0, "Routine CM / Inspection"))
            rows.append(
                {
                    "day_idx": d_idx,
                    "day": day,
                    "shift_idx": s_idx,
                    "shift_code": s_code,
                    "shift_label": s_label,
                    "base_crew_req": base_req,
                    "pm_extra_crew_req": pm_info[0],
                    "total_crew_req": base_req + pm_info[0],
                    "pm_window_flag": int(pm_info[0] > 0),
                    "pm_task_duration_hrs": pm_info[1],
                    "pm_task_desc": pm_info[2],
                    "reg_wage_inr_shift": reg_wage,
                    "ot_wage_inr_shift": ot_wage,
                    "night_diff_inr_shift": night_diff,
                }
            )
    return pd.DataFrame(rows)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)

    raw_materials = build_raw_materials(rng)
    mill_products = build_mill_products_demand(rng)
    conveyor_oee = build_conveyor_and_plant_oee()
    maintenance_shifts = build_maintenance_shifts()

    raw_materials.to_csv(DATA_DIR / "raw_materials.csv", index=False)
    mill_products.to_csv(DATA_DIR / "mill_products_demand.csv", index=False)
    conveyor_oee.to_csv(DATA_DIR / "conveyor_and_plant_oee.csv", index=False)
    maintenance_shifts.to_csv(DATA_DIR / "maintenance_shifts.csv", index=False)

    print(f"[01_generate_data] Generated 4 datasets (seed={SEED}) in {DATA_DIR}:")
    for name, df in [
        ("raw_materials.csv", raw_materials),
        ("mill_products_demand.csv", mill_products),
        ("conveyor_and_plant_oee.csv", conveyor_oee),
        ("maintenance_shifts.csv", maintenance_shifts),
    ]:
        print(f"  - {name:<28s} {len(df):2d} rows x {len(df.columns):2d} cols")


if __name__ == "__main__":
    main()
