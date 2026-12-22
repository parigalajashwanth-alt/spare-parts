# SpareFlow — Live Demo Guide (MF03)

Use this step-by-step walkthrough to demonstrate all required scenarios in **SpareFlow** (`http://127.0.0.1:3000/`).

> **Before starting:** Sign in at `#/login` with `store@spareflow.example` (or `purchase@spareflow.example` / `planthead@spareflow.example`, password `SpareFlowDemo#2026`). Keep Reference Date set to `2026-12-22`.

---

## 1. Planned Replenishment (Reorder)
1. Open **Dashboard** (`#/dashboard`) and check **Parts Running Low**.
2. Click **View** on `BRG-204` (or open **Parts & Stock** → `BRG-204`).
3. Inspect the inputs:
   - **Recorded / Counted:** `12 / 12` | **Set Aside:** `4` | **Available to Use:** `8`
   - **Order Again When Stock Reaches:** `8`
   - **Expected Demand (Next 30 Days):** `18.66` (includes `+3` open breakdown job `J002` and `+15%` machine condition uplift from `M01` bearing failure)
   - **Confirmed Purchase Orders:** `5` (`PO01`, arriving in `12 days`)
   - **Suggested Order Qty:** `21` units (under Policy `v2.0`)
4. Open **Orders & Urgent Requests** → **+ New Draft Purchase Order**, select `BRG-204` + `S01` (`Deccan Industrial Supplies`), enter `21` units, and save. Notice it creates a **Waiting for Approval** draft (`Store Officer` for ≤ ₹10,000) and never places a real order.

## 2. Urgent Breakdown Purchase (`BRG-204` vs `BRG204-A` Twist)
1. Open **Orders & Urgent Requests** → **Urgent Breakdown Check**.
2. Enter: Machine `M01`, Part `BRG-204`, How Many Needed `3`, Needed Within `24` hours → click **Check Urgent Options**.
3. Review the output:
   - **Available to Use stock (`8`) covers the `3` units now** (leaving `5` usable; immediate shortage = `0`).
   - **Later 30-day shortage:** shown clearly after accounting for `8` usable + `5` on order (`PO01` in 12 days) vs 30-day demand.
   - **Assumptions Used:** explicitly listed (4 units remain set aside for `J001`, `PO01` arrives in 12 days, unconfirmed substitutes are never assumed compatible).
   - **Suppliers for `BRG-204`:** `S01` (`12 days`) is marked **Too Late** for 24 hours.
   - **Possible Substitutes (Separate Check):** `BRG204-A` (`S02`, `1 day`, `+₹130/unit`) is flagged **Compatibility not confirmed** and requires **Maintenance Engineer** written approval + **Purchase Manager** review (missing return/warranty terms).

## 3. HIGH Too Much Stock (Overstock Risk)
1. Open **Too Much Stock & Checks** (`#/analytics`) → **Too Much Stock**.
2. Inspect the `HIGH` risk items and reasons:
   - **`FLT-40`:** **No Longer Used** (`obsolete`) with `48` units on hand (`0` recent usage).
   - **`BLT-B55`:** `40` usable + `35` incoming across **2 open Purchase Orders** (`PO03` & `PO04`), plus `36 months` shelf life.
   - **`VLV-30`:** `HIGH` importance low-use insurance spare — flagged **Needs engineer review** (do not reduce without Maintenance Engineer sign-off).

## 4. Part Search Where the First Match Is Unsuitable
1. Open **Part Search** (`#/search`).
2. Search `BRG204-A` or `bearing` with Machine = `M01`.
3. Observe match explanations (Part Code, common name, abbreviation, supplier code, machine fit):
   - **`BRG204-A`** is marked **Compatibility not confirmed** (`View Part` is disabled until the user ticks the confirmation checkbox).
   - **`BRG-305`** is marked **Does Not Fit** (`INCOMPATIBLE` with `M01`) and blocked in Draft Purchase Orders.
   - **`BRG-204`** is the only **Confirmed Fit** bearing for `M01`.

## 5. Try a Change (Changing Demand or Delivery Time)
1. Open **Too Much Stock & Checks** → **Try a Change**.
2. Select `BRG-204`, set **Usage Change** to `1.5` (+50% demand) → click **Test This Change**.
3. Observe how **Expected Run-Out Date** moves earlier (`~7 days`), **Suggested Order** increases (`+11` units), and **Cost Difference** updates while **Normal Plan** stays unchanged.
4. Next, try **Delivery Time in Days** = `20` to see **Buffer Stock Needed** increase.

---

## Model Limits & Decisions Requiring Human Approval
- **Forecasting Limits:** Linear trend assumes steady rate changes; sudden breakdown spikes (`SNS-02`, `GSK-15`), short-history parts (`SNS-09`, 6 weeks), and zero-history substitutes (`BRG204-A`) have wide uncertainty or require manual review.
- **Approvals Required (Never Automated):**
  - **Store Officer:** routine orders ≤ ₹10,000 and issuing usable stock.
  - **Purchase Manager:** orders ₹10,001–₹50,000, urgent orders, >25% price jumps (`S02` `BLT-A42` +45.1%), and suppliers with missing terms (`S02`).
  - **Plant Head:** orders > ₹50,000.
  - **Maintenance Engineer:** any unconfirmed substitute (`BRG204-A`) or reducing high-criticality low-use spares (`VLV-30`).
  - **Maintenance Manager:** releasing reserved/set-aside stock (`J001`).
