# Interview Defense Notes — Pure OR & Industrial Engineering Cheat Sheet
*Mathematical formulations, duality interpretations, formulation tightening lessons, and high-signal follow-up Q&A for the RINL Vizag Steel turnaround repository.*

---

## 1. Stage 1 — Raw Material Blending & Procurement LP

### Sets, Parameters & Decision Variables
- **Sets:** Iron ore sources $O$ (`ORE_NMDC_LF`, `ORE_PVT_REG`, `ORE_PELLET`), Coal sources $C$ (`COAL_AUS_HCC`, `COAL_DOM_WASH`, `COAL_PCI`), All $M = O \cup C$.
- **Variables:** $x_m \ge 0$ = daily procurement rate (tpd) of material $m \in M$.
- **Parameters:** Landed cost $c_m$ (₹/t); min/max supply bounds $L_m, U_m$ (tpd); chemical attributes $a_m^{\text{Fe}}, a_m^{\text{SiO}_2}, a_m^{\text{Ash}}, a_m^{\text{S}}, a_m^{\text{Moist}}$ (%); burden requirements $D_{\text{ore}} = 30{,}900\text{ tpd}$, $D_{\text{coal}} = 13{,}900\text{ tpd}$ (for $19{,}400\text{ tpd HM}$).

### Formulation
$$\min \sum_{m \in M} c_m x_m$$
Subject to:
- **Mass balances:** $\sum_{m \in O} x_m = D_{\text{ore}}$, $\sum_{m \in C} x_m = D_{\text{coal}}$
- **Linearized chemical specs:**
  - $\sum_{m \in O} (a_m^{\text{Fe}} - 63.0)\, x_m \ge 0$ &emsp; (and similarly $\text{SiO}_2 \le 3.8\%$)
  - $\sum_{m \in C} (a_m^{\text{Ash}} - 11.4)\, x_m \le 0$ &emsp; (and similarly $\text{S} \le 0.56\%$)
  - $\sum_{m \in M} (a_m^{\text{Moist}} - 6.0)\, x_m \le 0$
- **Explicit contract/supply bounds:** $L_m \le x_m \le U_m \quad \forall m \in M$ *(omitted from variable `upBound`/`lowBound` so CBC surfaces exact duals on named constraints).*

### Dual / Shadow Price Interpretation & Gotchas
| Constraint | Raw Dual $\pi$ (`constraint.pi`) | Linearized Impact (₹ Cr/yr) | Exact Re-Solve (₹ Cr/yr) | Why Match / Diverge? |
| :--- | :---: | :---: | :---: | :--- |
| `Quality_Coal_Ash_Max` (+0.5%) | `-1,414.73` | 358.88 | **358.88** | Same optimal basis — Envelope Theorem holds exactly |
| `Quality_Ore_Fe_Min` (-0.5%) | `+434.04` | 244.77 | **101.59** | **Basis change!** Relaxing Fe% pushes `ORE_PELLET` to its 2,000 tpd contract floor |
| `Cap_Max_COAL_PCI` (+500 tpd) | `-5,039.32`/t | 91.97 | **91.97** | Same basis; exact marginal saving per extra PCI tonne |
| `Cap_Max_ORE_NMDC_LF` (+1,000 tpd) | `-1,040.35`/t | 37.97 | **37.97** | Same basis; rail rake expansion value |
| `Quality_Coal_Sulfur_Max` | `0.00` | 0.00 | **0.00** | Slack = +257.24 t-% (complementary slackness) |
| `Quality_Total_Moisture_Max` | `0.00` | 0.00 | **0.00** | Slack = +5,302.84 t-% (non-binding) |

> **Interview Gold — Two Real LP Bugs We Caught & Fixed:**
> 1. **Variable Bounds Hide Duals:** Putting `upBound=U_m` on `LpVariable` *and* an explicit `x_m <= U_m` constraint lets CBC attach the shadow price to reduced cost `x_m.dj` instead of `constraint.pi` (giving `0.0`). Removing `upBound` from the variable fixed every binding dual cleanly.
> 2. **Ratio Linearization Scaling:** For a linearized constraint $\sum (a_m - \tau) x_m \le 0$, relaxing spec $\tau$ by $\Delta\tau$ shifts the effective RHS by $\Delta\tau \sum x_m$, so the annual saving is $|\pi| \cdot \Delta\tau \cdot D_{\text{cat}} \cdot 365 / 10^7$.

---

## 2. Stage 2 — Multi-Period Rolling Mill Campaign MILP

### Formulation
- **Sets:** Products $P = \{\text{REB, WRD, STR, SPB}\}$, Weeks $T = \{1, 2, 3, 4\}$.
- **Variables:** $x_{pt} \ge 0$ (production tonnes), $I_{pt} \ge 0$ (ending FG inventory), $y_{pt} \in \{0, 1\}$ (campaign setup binary).
$$\max \sum_{p \in P}\sum_{t \in T} \left( m_p x_{pt} - K_p y_{pt} - h_p I_{pt} \right)$$
Subject to:
- **Inventory balance:** $I_{pt} = I_{p,t-1} + x_{pt} - d_{pt}$ &emsp; (with $I_{p0} = \text{init}_p$, $I_{pT} = \text{min\_end}_p$)
- **Melt Shop liquid steel limit:** $\sum_{p \in P} x_{pt} / \gamma_p \le 108{,}000 \quad \forall t \in T$
- **Rolling-mill hours (run + changeover):** $\sum_{p \in P} (r_p x_{pt} + s_p y_{pt}) \le 710 \quad \forall t \in T$
- **Setup linking:** $x_{pt} \le M_{pt} y_{pt} \quad \forall p,t$

### Big-M Tightening Math & Results
- **Weak Big-M:** $M^{\text{weak}} = 50{,}000\text{ t}$ (valid because every stand cap $\le 48{,}000\text{ t}$).
- **Tightened Bound:**
  $$M_{pt}^{\text{tight}} = \min\!\left(\sum_{k=t}^{T} d_{pk} + I_{pT} - \mathbf{1}_{t=1} I_{p0},\; \text{Cap}_p^{\text{stand}},\; \frac{710 - s_p}{r_p},\; 108{,}000 \cdot \gamma_p\right)$$
- **Why Tightening Works:** In the LP relaxation, $y_{pt} = x_{pt} / M_{pt}$. Shrinking $M_{pt}$ forces the LP relaxation to pay a **larger fraction of setup cost $K_p$ and setup hours $s_p$**, cutting off fractional cheating solutions:
  - Weak Big-M LP Bound: **₹293.2501 Cr** (Integrality Gap: **1.553%**, Solve: **57.1 ms**)
  - Tight Bound LP Bound: **₹291.5141 Cr** (Integrality Gap: **0.952%**, Solve: **88.0 ms**)
  - Integer Optimum $z^*$ (both match identically!): **₹288.7649 Cr** (**13 setups, 290.0 hrs**)
  - **Integrality Gap Reduction:** **38.7%** (`1.553% -> 0.952%`).
  - *Note on Profit-Max Validity:* Earlier without $I_{pT} = I_{pT}^{\text{target}}$, remaining-demand bounds were **invalid** for a profit-maximizing model (because producing extra W4 inventory yielded positive margin $m_p - h_p$). Fixing the end-of-horizon order-book target eliminated the W4 artifact *and* made $M_{pt}^{\text{tight}}$ 100% mathematically exact.

- **Benchmark vs. Greedy Myopic Baseline:** Greedy runs **16 setups (368.0 hrs)** -> ₹283.687 Cr. MILP delivers **+₹5.078 Cr / 4-wk (+₹66.01 Cr/yr annualized)** and saves **78.0 changeover hours / 3 setups**.

---

## 3. Stage 3 — OEE, Little's Law & Maintenance Shift MILP

### Key IE Equations
- **OEE:** $\text{OEE} = A \times P \times Q = \frac{T_{\text{planned}} - T_{\text{unplanned}} - T_{\text{changeover}}}{T_{\text{planned}}} \times P \times Q$.  
  For `RMHP_BC4_HIGH`: $0.8109 \times 0.892 \times 0.976 = \mathbf{70.59\%}$ (`17,657 tpd HM`).
- **Little's Law:** $L = \lambda W$, where $\lambda = (19{,}400 / 0.435) / 24 = \mathbf{1{,}858.2\text{ tph}}$.
  - Mean outage cover ($W = 4.20\text{ h}$): $L = \mathbf{7{,}805\text{ t}}$ (deficit **4,405 t** vs. 3,400 t live stock).
  - Safe cover ($1.45 \times \text{MTTR} = 6.09\text{ h}$): $L = \mathbf{11{,}317\text{ t}}$ (deficit **7,917 t**, fits within **12,000 t** existing bin cap!).
- **Theory of Constraints Finding:** After PM+CBM (`₹14.5 Cr`) lifts BC-4 to `20,025 tpd`, **Rolling Mills (`20,063 tpd`)** become the next plant constraint—meaning the `₹65.0 Cr` Bypass only unlocks **+38 tpd** net system output (`₹4.1 Cr/yr` extra benefit) and trails Option 2 on 3-yr net value (**₹204.6 Cr vs. ₹242.8 Cr**).

### 7-Day × 3-Shift Maintenance Crew MILP
- **Variables:** Binary $r_{eds}$ (regular), $o_{eds}$ (overtime) for $e \in \{1..26\}$, $d \in \{\text{Mon..Sun}\}$, $s \in \{\text{S1, S2, S3}\}$.
- **Objective:** Minimize $\sum_{e,d,s} \left[(w^{\text{reg}} + \delta_s) r_{eds} + (w^{\text{ot}} + \delta_s) o_{eds}\right]$.
- **Constraints:**
  1. Coverage $\sum_e (r_{eds} + o_{eds}) \ge R_{ds}$ (baseline CM + locked BC-4 PM windows: `Tue S1`, `Thu S1`, `Sun S2`).
  2. One shift/day: $\sum_s (r_{eds} + o_{eds}) \le 1$.
  3. Labor cap: $\sum_{d,s} r_{eds} \le 5$, $\sum_{d,s} o_{eds} \le 1$.
  4. **Cyclic anti-clopening:** $r_{e,d,\text{S3}} + o_{e,d,\text{S3}} + r_{e,(d+1)\bmod 7,\text{S1}} + o_{e,(d+1)\bmod 7,\text{S1}} \le 1$.
- **Result:** Proven `Optimal` — **130 Regular + 7 OT shifts (5.11% OT)**, **₹2,79,425/week (₹1.45 Cr/yr)**.

---

## 4. Expected Interviewer Follow-Up Questions
1. **Why not include nonlinear slag chemistry (basicity $\text{CaO}/\text{SiO}_2$) in Stage 1?**  
   *Answer:* Basicity ratio constraints are linearizable via cross-multiplication ($(\text{CaO}_m - B_{\text{min}}\text{SiO}_{2,m})x_m \ge 0$) just like Fe%/Ash%/Sulfur%. True nonlinearity only enters via furnace coke-rate response curves, which can be handled via piecewise-linear SOS2 approximations or sequential LP (SLP).
2. **If CBC solves Stage 2 in <70 ms with 0 B&B nodes, why bother tightening Big-M?**  
   *Answer:* At 4 products × 4 weeks (16 binaries), CBC's built-in presolve/cuts close a 1.55% gap at the root node. At **real plant scale** (50 SKUs × 12 weeks × sequence-dependent changeovers = 3,000+ binaries), halving the root LP gap from 1.55% -> 0.95% exponentially shrinks the B&B tree and cuts runtime from hours to minutes.
3. **Why did Stage 1 Monte Carlo re-solve with SciPy HiGHS instead of PuLP CBC?**  
   *Answer:* PuLP/CBC validates exact model equivalence and exposes `.pi` duals for reporting, while `scipy.optimize.linprog(method='highs')` runs in-memory without spawning 500 OS subprocesses—cutting 500-trial exact recourse simulation from ~20 seconds to <0.4 seconds.
4. **How would you handle sequence-dependent roll changeovers in Stage 2?**  
   *Answer:* Replace binary $y_{pt}$ with arc variables $z_{p,q,t} \in \{0,1\}$ (transition from family $p$ to $q$ in week $t$) and MTZ/commodity-flow subtour elimination constraints, turning each week's campaign order into a prize-collecting asymmetric TSP linked across inventory periods.
5. **What if BC-4 outages are heavy-tailed (lognormal) instead of deterministic MTTR?**  
   *Answer:* Replace the deterministic $1.45\times\text{MTTR}$ buffer factor with a discrete-event simulation or quantile calculation $W_{0.95}$ from fitted lognormal/Weibull repair times, trading yard holding cost against furnace bank/turndown penalty.
