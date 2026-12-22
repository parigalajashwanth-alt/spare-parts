"""CSV import router for loading sample/updated data from the web UI."""
import io
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models.tables import (
    AuditLog,
    Part,
    UsageHistory,
    PurchaseOrder,
    StockMovement,
    MaintenanceJob,
    MachineCondition,
    User,
)

router = APIRouter(prefix="/import", tags=["CSV Import"])

ALLOWED_TABLES = {
    "parts": (Part, ["part_code", "description", "unit_price_inr", "criticality", "reorder_level", "system_qty", "reserved_qty", "physical_qty", "lifecycle_status"], "part_code"),
    "usage_history": (UsageHistory, ["part_code", "week_start", "qty_used", "usage_type"], None),
    "purchase_orders": (PurchaseOrder, ["po_id", "supplier_id", "part_code", "qty_ordered", "order_date", "status", "order_type"], "po_id"),
    "stock_movements": (StockMovement, ["date", "part_code", "qty", "reason"], None),
    "maintenance_jobs": (MaintenanceJob, ["job_id", "machine_id", "part_code", "qty", "required_date", "job_type", "status"], "job_id"),
    "machine_condition": (MachineCondition, ["record_id", "machine_id", "date"], "record_id"),
}


MAX_CSV_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CSV_ROWS = 5000
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _s(v, field: str = "text", default: str = "") -> str:
    if pd.isna(v):
        return default
    s = str(v)
    if s.lstrip().startswith(FORMULA_PREFIXES):
        raise HTTPException(
            status_code=400,
            detail=f"Spreadsheet formula characters (=, +, -, @) are not allowed in '{field}'.",
        )
    return s


def _d(v):
    if pd.isna(v) or str(v).strip() == "":
        return None
    try:
        return pd.to_datetime(v, format="mixed").date()
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid date value in CSV: '{v}'. Expected YYYY-MM-DD.")


def _i(v, min_val: int | None = None, field: str = "number"):
    if pd.isna(v) or str(v).strip() == "":
        return None
    try:
        val = int(float(v))
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid integer for '{field}': '{v}'.")
    if min_val is not None and val < min_val:
        raise HTTPException(status_code=400, detail=f"Invalid value for '{field}': {val} (must be >= {min_val}).")
    return val


def _f(v, min_val: float | None = None, field: str = "number"):
    if pd.isna(v) or str(v).strip() == "":
        return None
    try:
        val = float(v)
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid number for '{field}': '{v}'.")
    if min_val is not None and val < min_val:
        raise HTTPException(status_code=400, detail=f"Invalid value for '{field}': {val} (must be >= {min_val}).")
    return val


@router.get("/tables")
def list_import_tables():
    return {
        "tables": [
            {"name": k, "required_columns": v[1], "upsert_key": v[2]}
            for k, v in ALLOWED_TABLES.items()
        ]
    }


def require_store_officer(user: User = Depends(get_current_user)) -> User:
    if user.role != "Store Officer":
        raise HTTPException(
            status_code=403,
            detail=f"Role '{user.role}' is not authorised to import CSV data. Store Officer only.",
        )
    return user


@router.post("/csv")
async def import_csv(
    table: Literal["parts", "usage_history", "purchase_orders", "stock_movements", "maintenance_jobs", "machine_condition"] = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(require_store_officer),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")
    if file.content_type and file.content_type not in ("text/csv", "application/csv", "application/vnd.ms-excel", "text/plain", "application/octet-stream"):
        raise HTTPException(status_code=400, detail="Unsupported file content type. Please upload a .csv file.")
    raw = await file.read()
    if len(raw) == 0:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="CSV file exceeds maximum allowed size (2 MB).")
    if b"\x00" in raw:
        raise HTTPException(status_code=400, detail="Invalid binary content in CSV file.")
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception:
        raise HTTPException(status_code=400, detail="Could not parse CSV file. Check the formatting and columns.")
    if len(df) == 0:
        raise HTTPException(status_code=400, detail="CSV file contains headers only and no data rows.")
    if len(df) > MAX_CSV_ROWS:
        raise HTTPException(status_code=400, detail=f"CSV file exceeds maximum allowed rows ({MAX_CSV_ROWS}).")

    model_cls, required_cols, pk = ALLOWED_TABLES[table]
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing required column(s): {', '.join(missing)}")

    inserted = 0
    updated = 0
    change_notes: list[str] = []
    for _, r in df.iterrows():
        if table == "parts":
            pcode = _s(r["part_code"], field="part_code")
            existing = db.query(Part).filter(Part.part_code == pcode).first()
            vals = dict(
                part_code=pcode,
                description=_s(r["description"], field="description"),
                common_name=_s(r.get("common_name", ""), field="common_name"),
                abbreviation=_s(r.get("abbreviation", ""), field="abbreviation"),
                unit_price_inr=_f(r["unit_price_inr"], min_val=0.0, field="unit_price_inr"),
                criticality=_s(r["criticality"], field="criticality"),
                shelf_life_months=_i(r.get("shelf_life_months"), min_val=0, field="shelf_life_months"),
                reorder_level=_i(r["reorder_level"], min_val=0, field="reorder_level"),
                system_qty=_i(r["system_qty"], min_val=0, field="system_qty"),
                reserved_qty=_i(r["reserved_qty"], min_val=0, field="reserved_qty"),
                physical_qty=_i(r["physical_qty"], min_val=0, field="physical_qty"),
                lifecycle_status=_s(r["lifecycle_status"], field="lifecycle_status"),
            )
            if existing:
                old_sys = existing.system_qty
                for k, v in vals.items():
                    setattr(existing, k, v)
                updated += 1
                change_notes.append(f"{vals['part_code']} system_qty: {old_sys} -> {vals['system_qty']}")
            else:
                db.add(Part(**vals))
                inserted += 1
                change_notes.append(f"{vals['part_code']} created (system_qty: None -> {vals['system_qty']})")
        elif table == "usage_history":
            db.add(UsageHistory(
                part_code=_s(r["part_code"], field="part_code"),
                week_start=_d(r["week_start"]),
                qty_used=_i(r["qty_used"], field="qty_used"),
                usage_type=_s(r["usage_type"], field="usage_type"),
            ))
            inserted += 1
        elif table == "purchase_orders":
            poid = _s(r["po_id"], field="po_id")
            existing = db.query(PurchaseOrder).filter(PurchaseOrder.po_id == poid).first()
            vals = dict(
                po_id=poid,
                supplier_id=_s(r["supplier_id"], field="supplier_id"),
                part_code=_s(r["part_code"], field="part_code"),
                qty_ordered=_i(r["qty_ordered"], min_val=1, field="qty_ordered"),
                order_date=_d(r["order_date"]),
                promised_date=_d(r.get("promised_date")),
                actual_date=_d(r.get("actual_date")),
                qty_received=_i(r.get("qty_received"), min_val=0, field="qty_received") or 0,
                status=_s(r["status"], field="status"),
                order_type=_s(r["order_type"], field="order_type"),
            )
            if existing:
                for k, v in vals.items():
                    setattr(existing, k, v)
                updated += 1
            else:
                db.add(PurchaseOrder(**vals))
                inserted += 1
        elif table == "stock_movements":
            db.add(StockMovement(
                date=_d(r["date"]),
                part_code=_s(r["part_code"], field="part_code"),
                qty=_i(r["qty"], field="qty"),
                reason=_s(r["reason"], field="reason"),
            ))
            inserted += 1
        elif table == "maintenance_jobs":
            jid = _s(r["job_id"], field="job_id")
            existing = db.query(MaintenanceJob).filter(MaintenanceJob.job_id == jid).first()
            vals = dict(
                job_id=jid,
                machine_id=_s(r["machine_id"], field="machine_id"),
                part_code=_s(r["part_code"], field="part_code"),
                qty=_i(r["qty"], min_val=1, field="qty"),
                required_date=_d(r["required_date"]),
                job_type=_s(r["job_type"], field="job_type"),
                status=_s(r["status"], field="status"),
            )
            if existing:
                for k, v in vals.items():
                    setattr(existing, k, v)
                updated += 1
            else:
                db.add(MaintenanceJob(**vals))
                inserted += 1
        elif table == "machine_condition":
            existing = db.query(MachineCondition).filter(MachineCondition.record_id == str(r["record_id"])).first()
            vals = dict(
                record_id=str(r["record_id"]),
                machine_id=str(r["machine_id"]),
                date=_d(r["date"]),
                vibration_mm_s=_f(r.get("vibration_mm_s")),
                temperature_c=_f(r.get("temperature_c")),
                note=str(r.get("note", "") or ""),
            )
            if existing:
                for k, v in vals.items():
                    setattr(existing, k, v)
                updated += 1
            else:
                db.add(MachineCondition(**vals))
                inserted += 1

    summary_changes = "; ".join(change_notes[:5]) if change_notes else f"inserted={inserted}, updated={updated}"
    db.add(
        AuditLog(
            action="IMPORT_CSV",
            entity_type="CSVImport",
            entity_id=table,
            performed_by=f"{user.full_name} <{user.email}> ({user.role})",
            notes=f"CSV '{file.filename}' into {table} (inserted: 0 -> {inserted}, updated: {updated}). {summary_changes}",
        )
    )
    db.commit()
    return {
        "table": table,
        "filename": file.filename,
        "rows_processed": len(df),
        "inserted": inserted,
        "updated": updated,
        "message": f"Imported {inserted} new and updated {updated} row(s) in {table}.",
    }
