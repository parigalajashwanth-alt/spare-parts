"""Demand forecast router.

Uses scikit-learn LinearRegression on weekly usage history for exact
7 / 30 / 90-day demand forecasts, compares against the recent 12-week
average baseline, computes uncertainty bounds, and incorporates:
  - Open unreserved maintenance jobs (breakdown & planned) under Policy v2
  - Machine condition records (vibration, temperature, wear notes)
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from app.database import get_db
from app.models.tables import Compatibility, Machine, MachineCondition, MaintenanceJob, Part, UsageHistory
from app.policy import (
    parse_as_of,
    get_active_inventory_policy,
    get_open_breakdown_qty,
)

router = APIRouter(prefix="/forecast", tags=["Forecast"])


def _get_weekly_series(part_code: str, db: Session) -> pd.DataFrame:
    rows = (
        db.query(UsageHistory)
        .filter(UsageHistory.part_code == part_code)
        .order_by(UsageHistory.week_start)
        .all()
    )
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([{"week_start": r.week_start, "qty_used": r.qty_used, "usage_type": r.usage_type} for r in rows])
    df["week_start"] = pd.to_datetime(df["week_start"])
    return df


def _machine_condition_signals(part_code: str, db: Session) -> tuple[list[dict], float]:
    """Inspect latest MachineCondition records for machines compatible with this part."""
    compat_machines = [
        c.machine_id
        for c in db.query(Compatibility)
        .filter(Compatibility.part_code == part_code, Compatibility.status == "CONFIRMED")
        .all()
    ]
    if not compat_machines:
        return [], 0.0

    machines = {m.machine_id: m.machine_model for m in db.query(Machine).all()}
    alerts: list[dict] = []
    max_uplift = 0.0

    for mid in compat_machines:
        cond = (
            db.query(MachineCondition)
            .filter(MachineCondition.machine_id == mid)
            .order_by(MachineCondition.date.desc())
            .first()
        )
        if not cond:
            continue
        vib = cond.vibration_mm_s or 0.0
        temp = cond.temperature_c or 0.0
        note_l = (cond.note or "").lower()
        elevated = vib >= 6.0 or temp >= 75.0 or any(w in note_l for w in ("failure", "breakdown", "wear", "rising", "inspect"))
        if elevated:
            uplift = 0.15 if (vib >= 8.0 or temp >= 80.0 or "failure" in note_l or "breakdown" in note_l) else 0.08
            max_uplift = max(max_uplift, uplift)
            alerts.append({
                "machine_id": mid,
                "machine_model": machines.get(mid, mid),
                "date": cond.date.isoformat() if cond.date else None,
                "vibration_mm_s": cond.vibration_mm_s,
                "temperature_c": cond.temperature_c,
                "note": cond.note,
                "uplift_pct": round(uplift * 100),
            })
    return alerts, max_uplift


def _maintenance_plan_summary(part_code: str, db: Session) -> dict:
    jobs = db.query(MaintenanceJob).filter(MaintenanceJob.part_code == part_code).all()
    open_planned = sum(j.qty or 0 for j in jobs if j.status == "open" and j.job_type == "planned")
    open_breakdown = sum(j.qty or 0 for j in jobs if j.status == "open" and j.job_type == "breakdown")
    reserved_planned = sum(j.qty or 0 for j in jobs if j.status == "reserved")
    return {
        "open_breakdown_qty": open_breakdown,
        "open_planned_qty": open_planned,
        "reserved_job_qty": reserved_planned,
        "total_open_unreserved_qty": open_breakdown + open_planned,
    }


def compute_forecast(part_code: str, db: Session, as_of: Optional[str] = None) -> dict:
    part = db.query(Part).filter(Part.part_code == part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")

    ref_date = parse_as_of(as_of)
    policy = get_active_inventory_policy(ref_date)
    breakdown = get_open_breakdown_qty(part_code, db)
    maint = _maintenance_plan_summary(part_code, db)
    open_job_qty = maint["total_open_unreserved_qty"] if policy.include_open_breakdowns else 0
    cond_alerts, cond_uplift = _machine_condition_signals(part_code, db)

    df = _get_weekly_series(part_code, db)
    if df.empty:
        return {
            "part_code": part_code,
            "description": part.description,
            "has_history": False,
            "data_points_weeks": 0,
            "weekly_avg_qty": 0.0,
            "recent_12wk_weekly_avg": 0.0,
            "recent_12wk_monthly_avg": 0.0,
            "baseline": {"7d": 0.0, "30d": 0.0, "90d": 0.0},
            "forecast": None,
            "routine_forecast": None,
            "uncertainty": None,
            "open_breakdown_jobs": breakdown,
            "maintenance_plan": maint,
            "machine_condition_alerts": cond_alerts,
            "condition_uplift_pct": round(cond_uplift * 100),
            "open_breakdown_included": policy.include_open_breakdowns,
            "policy_version": policy.version,
            "as_of_date": ref_date.isoformat(),
            "model": "none (insufficient history)",
            "low_history_warning": True,
            "history": [],
            "note": "No usage history for this part. Manual human review required before ordering.",
        }

    y = df["qty_used"].astype(float).values
    n = len(y)
    t = np.arange(n).reshape(-1, 1)

    model = LinearRegression()
    model.fit(t, y)
    fitted = model.predict(t)
    residuals = y - fitted
    resid_std = float(np.std(residuals, ddof=1)) if n > 2 else float(np.std(y)) if n > 1 else 0.0

    tail12 = df.tail(12)["qty_used"].astype(float)
    recent_weekly = float(tail12.mean())
    baseline = {
        "7d": round(recent_weekly, 2),
        "30d": round(recent_weekly * (30.0 / 7.0), 2),
        "90d": round(recent_weekly * (90.0 / 7.0), 2),
    }

    routine_forecast = {}
    total_forecast = {}
    uncertainty = {}
    for days in (7, 30, 90):
        exact_weeks = days / 7.0
        full_w = int(np.floor(exact_weeks))
        frac_w = exact_weeks - full_w
        idx_full = np.arange(n, n + full_w).reshape(-1, 1)
        preds = np.maximum(model.predict(idx_full), 0.0) if full_w > 0 else np.array([])
        total_routine = float(preds.sum())
        if frac_w > 0:
            next_pred = float(max(model.predict(np.array([[n + full_w]])), 0.0))
            total_routine += next_pred * frac_w

        # Apply machine condition risk uplift if compatible machine shows elevated wear/vibration
        if cond_uplift > 0 and policy.include_open_breakdowns:
            total_routine = total_routine * (1.0 + cond_uplift)

        band = 1.28 * resid_std * float(np.sqrt(exact_weeks))
        routine_forecast[f"{days}d"] = round(total_routine, 2)
        total_val = total_routine + open_job_qty
        total_forecast[f"{days}d"] = round(total_val, 2)
        uncertainty[f"{days}d"] = {
            "low": round(max(0.0, total_val - band), 2),
            "high": round(total_val + band, 2),
            "std_dev": round(resid_std * float(np.sqrt(exact_weeks)), 2),
        }

    recent_rows = df.tail(16)
    history = [
        {"week_start": r.week_start.strftime("%Y-%m-%d"), "qty_used": int(r.qty_used), "usage_type": r.usage_type}
        for r in recent_rows.itertuples()
    ]

    low_history = n < 12
    note = (
        f"LinearRegression trained on {n} weeks of synthetic data under policy {policy.version} "
        f"(as of {ref_date.isoformat()}). "
        + (f"Includes {open_job_qty} open unreserved job unit(s). " if open_job_qty > 0 else "")
        + (f"Includes +{round(cond_uplift * 100)}% machine condition risk uplift. " if cond_uplift > 0 and policy.include_open_breakdowns else "")
        + ("Low history (<12 weeks): wide uncertainty; human review required." if low_history else "Human review required before ordering.")
    )

    return {
        "part_code": part_code,
        "description": part.description,
        "has_history": True,
        "data_points_weeks": n,
        "weekly_avg_qty": round(float(y.mean()), 2),
        "recent_12wk_weekly_avg": round(recent_weekly, 2),
        "recent_12wk_monthly_avg": baseline["30d"],
        "slope_per_week": round(float(model.coef_[0]), 4),
        "baseline": baseline,
        "routine_forecast": routine_forecast,
        "forecast": total_forecast,
        "uncertainty": uncertainty,
        "open_breakdown_jobs": breakdown,
        "maintenance_plan": maint,
        "machine_condition_alerts": cond_alerts,
        "condition_uplift_pct": round(cond_uplift * 100) if policy.include_open_breakdowns else 0,
        "open_breakdown_included": policy.include_open_breakdowns,
        "policy_version": policy.version,
        "as_of_date": ref_date.isoformat(),
        "model": "linear_regression_sklearn",
        "low_history_warning": low_history,
        "history": history,
        "note": note,
    }


@router.get("/{part_code}")
def forecast_demand(
    part_code: str,
    as_of: Optional[str] = Query(None, description="Reference date YYYY-MM-DD (default 2026-12-22)"),
    db: Session = Depends(get_db),
):
    return compute_forecast(part_code, db, as_of)
