"""Seed the SQLite database from CSV files in /data."""
import os
import pandas as pd
from datetime import date
from sqlalchemy.orm import Session
from app.database import engine, SessionLocal
from app.models.tables import (
    Base, Part, Supplier, SupplierPart, UsageHistory,
    PurchaseOrder, StockMovement, Machine, MachineCondition,
    MaintenanceJob, Compatibility, User
)
from app.auth import hash_password

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def to_date(val):
    if pd.isna(val) or val == "":
        return None
    return pd.to_datetime(val).date()


def to_int(val):
    if pd.isna(val):
        return None
    return int(val)


def to_float(val):
    if pd.isna(val):
        return None
    return float(val)


def seed():
    Base.metadata.create_all(bind=engine)
    db: Session = SessionLocal()

    # -- Parts --
    if db.query(Part).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "parts.csv"))
        for _, r in df.iterrows():
            db.add(Part(
                part_code=r.part_code,
                description=r.description,
                common_name=r.get("common_name", ""),
                abbreviation=r.get("abbreviation", ""),
                unit_price_inr=to_float(r.unit_price_inr),
                criticality=r.criticality,
                shelf_life_months=to_int(r.get("shelf_life_months")),
                reorder_level=to_int(r.reorder_level),
                system_qty=to_int(r.system_qty),
                reserved_qty=to_int(r.reserved_qty),
                physical_qty=to_int(r.physical_qty),
                lifecycle_status=r.lifecycle_status,
            ))
        db.commit()
        print("Parts seeded.")

    # -- Suppliers --
    if db.query(Supplier).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "suppliers.csv"))
        for _, r in df.iterrows():
            db.add(Supplier(supplier_id=r["supplier_id"], name=r["name"], contact_email=r["contact_email"]))
        db.commit()
        print("Suppliers seeded.")
    else:
        # Repair supplier names previously corrupted by pandas Series .name attribute
        df = pd.read_csv(os.path.join(DATA_DIR, "suppliers.csv"))
        updated = False
        for _, r in df.iterrows():
            sup = db.query(Supplier).filter(Supplier.supplier_id == r["supplier_id"]).first()
            if sup and str(sup.name).isdigit():
                sup.name = r["name"]
                updated = True
        if updated:
            db.commit()
            print("Suppliers repaired.")

    # -- SupplierParts --
    if db.query(SupplierPart).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "supplier_parts.csv"))
        for _, r in df.iterrows():
            db.add(SupplierPart(
                supplier_id=r.supplier_id,
                part_code=r.part_code,
                supplier_part_code=r.supplier_part_code,
                previous_price_inr=to_float(r.get("previous_price_inr")),
                current_price_inr=to_float(r.get("current_price_inr")),
                quoted_lead_days=to_int(r.get("quoted_lead_days")),
                urgent_delivery_days=to_int(r.get("urgent_delivery_days")),
                urgent_extra_cost_per_unit_inr=to_float(r.get("urgent_extra_cost_per_unit_inr")),
            ))
        db.commit()
        print("SupplierParts seeded.")

    # -- UsageHistory --
    if db.query(UsageHistory).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "usage_history.csv"))
        for _, r in df.iterrows():
            db.add(UsageHistory(
                part_code=r.part_code,
                week_start=to_date(r.week_start),
                qty_used=to_int(r.qty_used),
                usage_type=r.usage_type,
            ))
        db.commit()
        print("UsageHistory seeded.")

    # -- PurchaseOrders --
    if db.query(PurchaseOrder).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "purchase_orders.csv"))
        for _, r in df.iterrows():
            db.add(PurchaseOrder(
                po_id=r.po_id,
                supplier_id=r.supplier_id,
                part_code=r.part_code,
                qty_ordered=to_int(r.qty_ordered),
                order_date=to_date(r.order_date),
                promised_date=to_date(r.get("promised_date")),
                actual_date=to_date(r.get("actual_date")),
                qty_received=to_int(r.qty_received) or 0,
                status=r.status,
                order_type=r.order_type,
            ))
        db.commit()
        print("PurchaseOrders seeded.")

    # -- StockMovements --
    if db.query(StockMovement).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "stock_movements.csv"))
        for _, r in df.iterrows():
            db.add(StockMovement(date=to_date(r.date), part_code=r.part_code, qty=to_int(r.qty), reason=r.reason))
        db.commit()
        print("StockMovements seeded.")

    # -- Machines --
    if db.query(Machine).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "machines.csv"))
        for _, r in df.iterrows():
            db.add(Machine(machine_id=r.machine_id, machine_model=r.machine_model, production_line=r.production_line))
        db.commit()
        print("Machines seeded.")

    # -- MachineCondition --
    if db.query(MachineCondition).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "machine_condition.csv"))
        for _, r in df.iterrows():
            db.add(MachineCondition(
                record_id=r.record_id,
                machine_id=r.machine_id,
                date=to_date(r.date),
                vibration_mm_s=to_float(r.get("vibration_mm_s")),
                temperature_c=to_float(r.get("temperature_c")),
                note=r.get("note", ""),
            ))
        db.commit()
        print("MachineCondition seeded.")

    # -- MaintenanceJobs --
    if db.query(MaintenanceJob).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "maintenance_jobs.csv"))
        for _, r in df.iterrows():
            db.add(MaintenanceJob(
                job_id=r.job_id,
                machine_id=r.machine_id,
                part_code=r.part_code,
                qty=to_int(r.qty),
                required_date=to_date(r.required_date),
                job_type=r.job_type,
                status=r.status,
            ))
        db.commit()
        print("MaintenanceJobs seeded.")

    # -- Compatibility --
    if db.query(Compatibility).count() == 0:
        df = pd.read_csv(os.path.join(DATA_DIR, "compatibility.csv"))
        for _, r in df.iterrows():
            db.add(Compatibility(
                part_code=r.part_code,
                machine_id=r.machine_id,
                status=r.status,
                substitute_for=r.get("substitute_for") if pd.notna(r.get("substitute_for")) else None,
            ))
        db.commit()
        print("Compatibility seeded.")

    # -- Demo Users (hashed local passwords, no hardcoded prod secret) --
    demo_pw = os.environ.get("SPAREFLOW_DEMO_PASSWORD", "SpareFlowDemo#2026")
    demo_users = [
        ("viewer@spareflow.example", "Demo Requester", "Requester"),
        ("store@spareflow.example", "Demo Store Officer", "Store Officer"),
        ("purchase@spareflow.example", "Demo Purchase Manager", "Purchase Manager"),
        ("planthead@spareflow.example", "Demo Plant Head", "Plant Head"),
        ("engineer@spareflow.example", "Demo Maintenance Engineer", "Maintenance Engineer"),
        ("maintmgr@spareflow.example", "Demo Maintenance Manager", "Maintenance Manager"),
    ]
    created_users = 0
    for email, full_name, role in demo_users:
        if not db.query(User).filter(User.email == email).first():
            db.add(User(
                email=email,
                full_name=full_name,
                password_hash=hash_password(demo_pw),
                role=role,
                account_status="Approved",
                is_demo=1,
            ))
            created_users += 1
    if created_users:
        db.commit()
        print(f"{created_users} demo users seeded.")

    # -- Demo Admin user (password loaded strictly from .env ADMIN_DEMO_PASSWORD) --
    admin_pw = os.environ.get("ADMIN_DEMO_PASSWORD", "").strip()
    if admin_pw:
        admin_user = db.query(User).filter(User.email == "admin@spareflow.example").first()
        if not admin_user:
            db.add(User(
                email="admin@spareflow.example",
                full_name="Demo Admin",
                password_hash=hash_password(admin_pw),
                role="Admin",
                is_demo=1,
            ))
            db.commit()
            print("Demo Admin user seeded from ADMIN_DEMO_PASSWORD.")
        else:
            admin_user.password_hash = hash_password(admin_pw)
            admin_user.role = "Admin"
            db.commit()

    db.close()
    print("All tables seeded.")


if __name__ == "__main__":
    seed()
