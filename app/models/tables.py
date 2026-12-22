from sqlalchemy import Column, String, Integer, Float, Date, DateTime, Text, Enum, ForeignKey
from sqlalchemy.sql import func
from app.database import Base


class Part(Base):
    __tablename__ = "parts"
    part_code = Column(String, primary_key=True)
    description = Column(String)
    common_name = Column(String)
    abbreviation = Column(String)
    unit_price_inr = Column(Float)
    criticality = Column(String)       # HIGH / MEDIUM / LOW
    shelf_life_months = Column(Integer, nullable=True)
    reorder_level = Column(Integer)
    system_qty = Column(Integer)
    reserved_qty = Column(Integer)
    physical_qty = Column(Integer)
    lifecycle_status = Column(String)  # active / obsolete


class Supplier(Base):
    __tablename__ = "suppliers"
    supplier_id = Column(String, primary_key=True)
    name = Column(String)
    contact_email = Column(String)


class SupplierPart(Base):
    __tablename__ = "supplier_parts"
    id = Column(Integer, primary_key=True, autoincrement=True)
    supplier_id = Column(String, ForeignKey("suppliers.supplier_id"))
    part_code = Column(String, ForeignKey("parts.part_code"))
    supplier_part_code = Column(String)
    previous_price_inr = Column(Float, nullable=True)
    current_price_inr = Column(Float, nullable=True)
    quoted_lead_days = Column(Integer, nullable=True)
    urgent_delivery_days = Column(Integer, nullable=True)
    urgent_extra_cost_per_unit_inr = Column(Float, nullable=True)


class UsageHistory(Base):
    __tablename__ = "usage_history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    part_code = Column(String, ForeignKey("parts.part_code"))
    week_start = Column(Date)
    qty_used = Column(Integer)
    usage_type = Column(String)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    po_id = Column(String, primary_key=True)
    supplier_id = Column(String)
    part_code = Column(String, ForeignKey("parts.part_code"))
    qty_ordered = Column(Integer)
    order_date = Column(Date)
    promised_date = Column(Date, nullable=True)
    actual_date = Column(Date, nullable=True)
    qty_received = Column(Integer, default=0)
    status = Column(String)   # open / received / cancelled
    order_type = Column(String)  # routine / urgent
    created_by_email = Column(String, nullable=True)


class StockMovement(Base):
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date)
    part_code = Column(String, ForeignKey("parts.part_code"))
    qty = Column(Integer)
    reason = Column(String)


class Machine(Base):
    __tablename__ = "machines"
    machine_id = Column(String, primary_key=True)
    machine_model = Column(String)
    production_line = Column(String)


class MachineCondition(Base):
    __tablename__ = "machine_condition"
    record_id = Column(String, primary_key=True)
    machine_id = Column(String, ForeignKey("machines.machine_id"))
    date = Column(Date)
    vibration_mm_s = Column(Float, nullable=True)
    temperature_c = Column(Float, nullable=True)
    note = Column(Text, nullable=True)


class MaintenanceJob(Base):
    __tablename__ = "maintenance_jobs"
    job_id = Column(String, primary_key=True)
    machine_id = Column(String, ForeignKey("machines.machine_id"))
    part_code = Column(String, ForeignKey("parts.part_code"))
    qty = Column(Integer)
    required_date = Column(Date)
    job_type = Column(String)   # planned / breakdown
    status = Column(String)     # reserved / open / done


class Compatibility(Base):
    __tablename__ = "compatibility"
    id = Column(Integer, primary_key=True, autoincrement=True)
    part_code = Column(String, ForeignKey("parts.part_code"))
    machine_id = Column(String, ForeignKey("machines.machine_id"))
    status = Column(String)        # CONFIRMED / UNCONFIRMED
    substitute_for = Column(String, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, server_default=func.now())
    action = Column(String)        # e.g. CREATE_DRAFT_PO, APPROVE_PO, REJECT_PO
    entity_type = Column(String)   # PurchaseOrder
    entity_id = Column(String)
    performed_by = Column(String, default="system")
    notes = Column(Text, nullable=True)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="Requester")
    account_status = Column(String, nullable=False, default="Approved")
    is_demo = Column(Integer, default=0)
    created_at = Column(DateTime, server_default=func.now())


class PartRequest(Base):
    __tablename__ = "part_requests"
    id = Column(Integer, primary_key=True, autoincrement=True)
    request_id = Column(String, unique=True, index=True, nullable=False)
    requester_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    requester_email = Column(String, nullable=False)
    requester_name = Column(String, nullable=False)
    part_code = Column(String, ForeignKey("parts.part_code"), nullable=False)
    machine_id = Column(String, ForeignKey("machines.machine_id"), nullable=False)
    qty = Column(Integer, nullable=False)
    needed_by_date = Column(Date, nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="Pending Review")  # Pending Review, Draft Created, Rejected
    linked_po_id = Column(String, nullable=True)
    reviewed_by = Column(String, nullable=True)
    review_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    jti = Column(String, primary_key=True)
    expires_at = Column(Float, nullable=False)
