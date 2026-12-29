# Executive Case Brief — RINL Visakhapatnam Steel Plant Turnaround
**Prepared for:** Plant Operations Leadership & Strategy Review  
**Scope:** Raw Material Blending, Rolling Mill Campaign Scheduling & RMHP Conveyor Reliability  
**Basis:** *Independent Operations Research & Industrial Engineering Case Study (Simulated operational data calibrated to public 7.3 MTPA benchmarks; not affiliated with RINL).*

---

## 1. Operational Problem Statement
RINL Visakhapatnam Steel Plant (7.3 MTPA liquid steel capacity, 3 Blast Furnaces) faces a tight post-revival viability threshold of **>= 19,000 tonnes/day hot metal (~94% target utilization)**. Unlike peers with captive iron ore reserves, Vizag Steel relies entirely on external iron ore and imported coking coal while simultaneously absorbing frequent unplanned stoppages in its Raw Material Handling Plant (RMHP).

## 2. Root Causes Identified
1. **Unoptimized Raw Material Procurement Mix:** Fixed historical purchasing ratios over-index on imported Australian Hard Coking Coal (`68%` of coal blend) and merchant pellets (`26%` of ore blend), inflating daily burden cost to **₹41.82 Cr/day (₹21,556/t HM)**.
2. **Myopic Weekly Rolling Mill Scheduling:** Running all 4 product families (Rebars, Wire Rods, Structurals, Special Bars) every week incurs **16 roll changeovers / 4 weeks (368.0 hrs downtime, ₹7.88 Cr setup cost)** and saturates peak rolling hours in Week 2, causing missed contribution margin.
3. **Single-Point Conveyor Bottleneck & Thin Buffer:** **BC-4 BF Highline Feed** operates at **70.59% OEE** (`81.09%` Availability, `89.2%` Performance, `97.6%` Quality), constraining effective plant feed to **17,657 tpd HM** (**-1,343 tpd below** the 19,000 tpd viability threshold). Live surge buffering is only **3,400 t (1.83 hrs)** against a **4.2 hr MTTR**.

## 3. OR Formulations & Key Trade-Offs

| Workstream | Model Type | Core Decision & Trade-Off | Key Analytical Finding |
| :--- | :--- | :--- | :--- |
| **Stage 1: Blending & Procurement** | Continuous LP (`PuLP/CBC`) + 500-Trial Recourse MC (`HiGHS`) | Cost vs. chemical bounds (`Fe >= 63.0%`, `Ash <= 11.4%`, `S <= 0.56%`, `Moist <= 6.0%`) & supplier caps | Binding levers: Coal Ash (`+0.5%` = **₹358.9 Cr/yr**), Ore Fe (`-0.5%` = **₹101.6 Cr/yr**), PCI cap (`+500 tpd` = **₹92.0 Cr/yr**), NMDC quota (`+1,000 tpd` = **₹38.0 Cr/yr**) |
| **Stage 2: Mill Campaign Scheduling** | 4-Week Multi-Period MILP (`PuLP/CBC`) | Campaign setup cost/downtime vs. FG inventory holding cost across liquid steel & mill-hour limits | Optimal consolidation runs **13 setups** (skips WRD in W2, STR in W3, SPB in W4) vs. **16** greedy. Tight bounds cut LP gap **1.55% -> 0.95% (-38.7%)** |
| **Stage 3: Reliability & Crew Roster** | OEE + Little's Law ($L = \lambda W$) + 7×3 Shift MILP (`PuLP/CBC`) | Low-capex PM+CBM (**₹14.5 Cr**) vs. Heavy-capex Bypass (**₹65.0 Cr**); regular vs. OT shift cost | **Theory of Constraints win:** Option 2 beats Option 3 on 3-yr net value (**₹242.8 Cr vs. ₹204.6 Cr**) because Rolling Mills cap downstream throughput at **20,063 tpd** |

## 4. Quantified Financial & Operational Impact
- **Stage 1 — Procurement Cost Savings:** **₹948.48 Cr/yr (-6.21%)**, reducing burden cost from **₹21,556/t to ₹20,217/t HM** (500-trial Monte Carlo P50: **₹14,220 Cr/yr**; P95: **₹15,355 Cr/yr**; CaR95: **+₹1,135 Cr/yr**).
- **Stage 2 — Rolling Mill Margin Uplift:** **+₹5.08 Cr / 4 weeks (₹66.0 Cr/yr annualized)** vs. greedy myopic baseline, eliminating **3 changeovers (78.0 mill-hours / 4 weeks)**.
- **Stage 3 — Bottleneck Recovery & Workforce:**
  - **PM + Condition Monitoring (Option 2, ₹14.5 Cr Capex, ₹6.5 Cr/yr Opex — *dependent on assumed uptime gains*):** Assuming full realization (`unplanned downtime 3.45 → 1.85 h/d`, `performance 89.2% → 92.6%`, `quality 97.6% → 98.2%`), raises BC-4 OEE from **70.59% -> 80.06%**, lifting effective capacity from **17,657 -> 20,025 tpd HM**, delivering **₹85.76 Cr/yr net benefit** (**1,674.4% 3-yr ROI**, **2.0-month payback**). At **10% realization**, 3-yr ROI turns negative (**−48.6%**, `70.0 mo` payback); at **25%/50%/75%**, ROI is **232.3% / 706.1% / 1,186.7%**. See `outputs/results/stage3_pm_cbm_sensitivity.csv`.
  - **Maintenance Crew Roster MILP:** Covers all 137 weekly person-shifts—including locked PM windows (`Tue S1`, `Thu S1`, `Sun S2`)—with a lean 26-technician pool (**130 Regular + 7 OT shifts, 5.1% OT share**) at **₹2,79,425/week** (**₹1.45 Cr/yr**), zero clopening turnarounds.

## 5. Recommended 90-Day Rollout Roadmap
- **Days 1–30 (Stabilize & Quick Wins):** Deploy Stage 1 daily blending LP in RMHP/Procurement; lock `Tue S1 / Thu S1 / Sun S2` PM windows on BC-4 using the 26-tech roster MILP; execute priority rail-quota negotiations for NMDC ore & PCI capacity.
- **Days 31–60 (Buffer & Condition Monitoring):** Install vibration/thermal idler sensors, hot-vulcanized splice kits, and chute liners (**₹14.5 Cr Phase-1 package**); expand BC-4 live surge buffer toward the **11,317 t (6.09 hr)** Little's Law safe target (within existing **12,000 t** bin envelope).
- **Days 61–90 (Campaign Integration & Phase-2 Gate):** Go live with the 4-week rolling campaign MILP coupled to Melt Shop caster schedules; track BC-4 OEE >= `80%` and defer the **₹65.0 Cr bypass capex** until sustained order-book demand exceeds `20,000 tpd` and Rolling Mills debottlenecking is funded.
