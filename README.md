# RINL Visakhapatnam Steel Plant (Vizag Steel) — Raw Material Blending, Campaign Scheduling & Conveyor Reliability Turnaround

*Independent Operations Research & Industrial Engineering Case Study | Public Benchmarks & Simulated Operational Data*

![Python](https://img.shields.io/badge/Python-3.13-blue)
![Optimization](https://img.shields.io/badge/OR%20Solver-PuLP%20CBC%20%7C%20SciPy%20HiGHS-green)
![Focus](https://img.shields.io/badge/Focus-LP%20%7C%20MILP%20%7C%20OEE%20%7C%20Little's%20Law-teal)

> **Disclaimer:** This is an independent portfolio case study created for Operations Research and Industrial Engineering demonstration purposes. It is **not affiliated with, endorsed by, or sourced from internal data of Rashtriya Ispat Nigam Limited (RINL / Vizag Steel)**. All operational tables are deterministically simulated (`seed=42`) and calibrated to publicly reported plant benchmarks (7.3 MTPA liquid steel capacity, 3 Blast Furnaces, no captive iron ore mines, long-products portfolio, Visakhapatnam coastal facility).

---

## Executive Summary

Post-revival operational viability at Vizag Steel hinges on sustaining **>= 19,000 tonnes/day hot metal (~94% utilization)** while managing two structural pressures:
1. **No captive iron ore mines** — full exposure to external ore, domestic washery constraints, and seaborne Australian coking coal price volatility.
2. **RMHP conveyor unreliability** — unplanned highline belt stops starving Blast Furnaces 1–3 below the 19,000 tpd threshold.

This repository delivers a **3-stage, end-to-end Operations Research turnaround pipeline** connecting procurement optimization, multi-period steelmaking-to-rolling-mill campaign scheduling, and conveyor reliability/workforce optimization.

### Executive KPI Impact Summary

| Stage / Workstream | OR Methodology | Baseline / Benchmark | Optimized Result | Quantified Impact |
| :--- | :--- | :--- | :--- | :--- |
| **Stage 1: Raw Material Blending** | Continuous LP (`PuLP/CBC`) + Dual Extraction | ₹41.82 Cr/day (₹21,556/t HM) | ₹39.22 Cr/day (₹20,217/t HM) | **₹948.48 Cr/yr saved (-6.21%)** |
| **Stage 1: Cost-at-Risk Stress** | 500-Trial Recourse Monte Carlo (`HiGHS`) | Naive P95: ₹16,600 Cr/yr | LP P50: ₹14,220 / P95: ₹15,355 Cr/yr | **₹946.3 Cr/yr mean savings** (`±20%` HCC shock) |
| **Stage 2: Campaign Scheduling** | 4-Week Multi-Period MILP (`PuLP/CBC`) | Greedy: ₹283.69 Cr (16 setups / 368 h) | MILP: ₹288.76 Cr (13 setups / 290 h) | **+₹5.08 Cr/4-wk (+₹66.0 Cr/yr)**, **78.0 h saved** |
| **Stage 2: Formulation Tightness** | Weak Big-M (`50k`) vs. Exact Tight Bound ($M_{pt}$) | LP Gap: **1.553%** (`57.1 ms`) | LP Gap: **0.952%** (`88.0 ms`) | **-38.7% integrality gap** (exact same $z^*$) |
| **Stage 3: OEE & Bottleneck** | OEE (`A×P×Q`) + Little's Law ($L = \lambda W$) | BC-4: **70.59% OEE** (`17,657 tpd HM`) | Buffer: `1.83 h` vs `6.09 h` safe target | **-1,343 tpd deficit**; **7,917 t buffer shortfall** |
| **Stage 3: Reliability Strategy*** | 3-Yr Capex vs. PM+CBM Comparison | Reactive: `17,657 tpd` (₹0 net) | **PM+CBM (`₹14.5 Cr`)**: `20,025 tpd` | **1,674.4% 3-yr ROI \| 2.0 mo payback** *(assumes full uptime gain; see table below)* |
| **Stage 3: Crew Scheduling** | 7-Day × 3-Shift Binary MILP (`PuLP/CBC`) | — | 130 Reg + 7 OT shifts (`26` techs) | **₹2,79,425/wk** (`5.11%` OT, zero clopenings) |

*\*Option 2 (PM + CBM) ROI depends directly on assumed uptime/OEE gains (`unplanned downtime 3.45 → 1.85 h/d`, `performance 89.2% → 92.6%`, `quality 97.6% → 98.2%`). Sensitivity table (`outputs/results/stage3_pm_cbm_sensitivity.csv`):*

| Assumed Gain Realized | Unplanned DT (h/d) | BC-4 OEE | System HM (tpd) | Net Annual Benefit | 3-Yr Net Value | 3-Yr ROI | Payback |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **10%** | 3.29 | 71.51% | 17,888 | ₹2.49 Cr/yr | −₹7.04 Cr | **−48.6%** | 70.0 mo |
| **25%** | 3.05 | 72.91% | 18,236 | ₹16.06 Cr/yr | ₹33.69 Cr | **232.3%** | 10.8 mo |
| **50%** | 2.65 | 75.26% | 18,823 | ₹38.96 Cr/yr | ₹102.38 Cr | **706.1%** | 4.5 mo |
| **75%** | 2.25 | 77.64% | 19,420 | ₹62.19 Cr/yr | ₹172.08 Cr | **1,186.7%** | 2.8 mo |
| **100% (Base Case)** | 1.85 | 80.06% | 20,025 | ₹85.76 Cr/yr | ₹242.78 Cr | **1,674.4%** | 2.0 mo |

---

## Visual Results

### Stage 1 — Raw Material Blending LP, Shadow Prices & Monte Carlo Sensitivity
![Stage 1 Blending LP and Sensitivity](outputs/charts/01_blending_lp_and_sensitivity.png)

### Stage 2 — 4-Week Rolling Mill Campaign MILP & Formulation Tightness
![Stage 2 Rolling Mill Campaign MILP](outputs/charts/02_rolling_mill_campaign_milp.png)

### Stage 3 — Conveyor OEE Bottleneck Diagnostics & Maintenance Shift Roster MILP
![Stage 3 Conveyor OEE and Maintenance Shift MILP](outputs/charts/03_conveyor_oee_and_shift_milp.png)

---

## Repository Structure

```text
rinl-vizag-steel-or-turnaround/
├── data/
│   ├── raw_materials.csv                 # 6 ore & coal sources (costs, caps, Fe%, Ash%, S%, SiO2%, Moisture%)
│   ├── mill_products_demand.csv          # 4 long-product families, margins, yields, setup costs, 4-wk demand
│   ├── conveyor_and_plant_oee.csv        # 8 RMHP conveyor lines & plant stages (OEE, MTBF/MTTR, buffers)
│   └── maintenance_shifts.csv            # 7-day x 3-shift crew demand, wages, OT rates, locked PM windows
├── src/
│   ├── 01_generate_data.py               # Reproducible seeded data generator (seed=42)
│   ├── 02_blending_procurement_lp.py     # Stage 1: Blending LP + Duals + 500-trial Monte Carlo
│   ├── 03_rolling_mill_scheduling_milp.py# Stage 2: Campaign MILP + Weak vs Tight Big-M + Greedy benchmark
│   ├── 04_conveyor_oee_maintenance_milp.py# Stage 3: OEE + Little's Law + Capex/PM ROI + Shift MILP
│   └── run_all.py                        # Master runner & Executive KPI Summary Table
├── outputs/
│   ├── charts/                           # 300 DPI publication-grade PNG dashboards (3 charts)
│   └── results/                          # Stage CSV tables & JSON summaries
├── docs/
│   ├── EXECUTIVE_CASE_BRIEF.md           # 1-page Plant Manager & Executive Decision Brief
│   └── INTERVIEW_DEFENSE_NOTES.md        # Pure-OR math formulations, duals, Big-M & Q&A cheat sheet
├── requirements.txt
├── .gitignore
└── README.md
```

---

## Quickstart & Reproducibility

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the full 4-script OR turnaround pipeline
python src/run_all.py
```

All outputs are regenerated deterministically (`seed=42`) in ~15–20 seconds with proven `Optimal` solver statuses across every LP and MILP.

---

## Methodology Highlights & Deep-Dive Docs
- **[Executive Case Brief](docs/EXECUTIVE_CASE_BRIEF.md):** Problem -> Root Causes -> Formulations & Trade-Offs -> Quantified Impact -> 90-Day Rollout.
- **[Interview Defense Notes](docs/INTERVIEW_DEFENSE_NOTES.md):** Full mathematical notation (sets, variables, constraints), linearized dual/shadow price derivation (including basis-change behavior on `Ore Fe% Min -0.5%`), Big-M tightening mechanics, and Theory of Constraints discussion.

### Key OR Engineering Takeaways
1. **Explicit Dual Extraction:** Keeping supply bounds as named constraints (rather than variable `upBound`/`lowBound`) guarantees exact non-zero `constraint.pi` values in PuLP/CBC instead of pushing duals onto variable reduced costs.
2. **Valid Tight Bounds in Profit-Max MILPs:** Remaining-demand upper bounds $M_{pt}$ require an explicit end-of-horizon inventory target ($I_{pT} = I_{pT}^{\text{target}}$) to prevent artificial Week-4 overproduction artifacts and ensure identical integer optima across Weak and Tight formulations.
3. **Theory of Constraints Capital Discipline:** Because Rolling Mills cap downstream throughput at **20,063 tpd**, a **₹14.5 Cr** PM + Condition Monitoring program on BC-4 delivers **₹242.78 Cr** in 3-year net value—outperforming a **₹65.0 Cr** redundant conveyor bypass (**₹204.60 Cr**).

---

*Built with Python, PuLP (CBC), SciPy (HiGHS), Pandas, NumPy, Matplotlib, and Seaborn.*
