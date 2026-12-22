# SpareFlow Architecture & ML Method

## System Architecture

```mermaid
flowchart LR
  UI["React + Vite Frontend (SpareFlow)<br/>Hash Routing · Responsive · Line Icons"] -->|/api proxy| API["FastAPI Backend"]

  subgraph Core["Core Services & Engines"]
    POL["Policy Engine (app/policy.py)<br/>v1 vs v2 by Effective Date"]
    ML["ML & Analytics<br/>LinearRegression Forecast · Overstock · What-If · Anomalies"]
    SEARCH["Intelligent Search<br/>TF-IDF Cosine + Fuzzy Matching + Compat Gate"]
    RAG["Policy RAG (app/rag.py)<br/>TF-IDF Chunks + Optional Gemini"]
    AUTH["Auth & RBAC (app/auth.py)<br/>PBKDF2 + HMAC Tokens"]
  end

  subgraph Agents["Role-Scoped Multi-Agent Coordinator"]
    COORD["Coordinator<br/>Facts vs AI Suggestions + Human Review Gate"]
    DEM["DemandInventoryAgent<br/>(Stock, Forecast, Overstock, Breakdowns)"]
    PROC["ProcurementSearchAgent<br/>(Search, Compat, Suppliers, Policy RAG)"]
    COORD --> DEM
    COORD --> PROC
  end

  API --> Core
  API --> Agents
  Core --> DB[("SQLite (spare_parts.db)<br/>Parts, Usage, POs, Jobs, Users, AuditLog")]
  RAG --> DOCS["data/docs/*.md<br/>(v1 & v2 Policies, Compat, Approvals, Suppliers)"]
```

---

## ML / Forecasting Method & Limitations

### Method (`app/routers/forecast.py`)
- **Model:** `scikit-learn` `LinearRegression` fitted on weekly `usage_history` (`t = 0 .. n-1`) for each part.
- **Horizons:** Exact **7-day**, **30-day**, and **90-day** projections using fractional week weighting (`days / 7.0`), compared against a **12-week recent-average baseline**.
- **Uncertainty:** Residual standard deviation `resid_std` scaled by `√(days / 7.0)` to produce an 80% uncertainty band (`±1.28σ`).
- **Policy v2 Integration:** When `as_of >= 2026-10-01`, open unreserved `breakdown` jobs (`maintenance_jobs.csv`) are added to demand, while `reserved` jobs are excluded.
- **What-If Sensitivity:** Multiplying demand (e.g., `1.5×` on `BRG-204`) shortens `days_to_stockout` from ~11 days to ~7 days and increases `suggested_reorder_qty` and `reorder_cost_inr` while keeping the baseline fixed for comparison.

### Model Limitations
1. **Linear trend assumption:** Cannot capture complex seasonality or sudden step-changes (e.g., breakdown spikes on `SNS-02` / `GSK-15`).
2. **Sparse / zero-history parts:** New parts (`SNS-09` with 6 weeks) produce wide uncertainty; unstocked substitutes (`BRG204-A` with 0 weeks) cannot be forecast by ML and return `has_history: false`.
3. **Synthetic dataset:** Trained strictly on 52 weeks of synthetic plant history; requires human validation before any real-world procurement.

---

## Decisions Requiring Store / Purchase / Engineering Approval
1. **All Purchase Orders:** System only creates `pending_approval` drafts (`Store Officer` ≤ ₹10k, `Purchase Manager` ₹10k–₹50k & urgent, `Plant Head` > ₹50k).
2. **Unconfirmed Substitutes (`BRG204-A`):** Never assumed compatible; requires written **Maintenance Engineer** approval.
3. **Physical Count Mismatch (`FLT-25`):** Store verification required before ordering.
4. **Supplier Price Rise >25% (`S02` `BLT-A42` +45.1%) & Missing Terms (`S02`):** Requires **Purchase Manager** review.
5. **High-Criticality Low-Use Spares (`VLV-30`):** Cannot be reduced without **Maintenance Engineer** review.
