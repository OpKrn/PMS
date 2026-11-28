from __future__ import annotations

import csv
import html
import math
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator, Sequence


ROLES = ("Requester", "Approver", "Procurement Officer", "Receiver", "Administrator")
RECEIPT_STATUSES = ("Issued", "PartiallyReceived", "Received", "Cancelled")
INVOICE_STATUSES = ("Unmatched", "Pending", "PartiallyPaid", "Paid", "Disputed")


class ProcurementService:
    """SQLite-backed business rules for the local single-organization prototype."""

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connection() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    display_name TEXT NOT NULL UNIQUE,
                    role TEXT NOT NULL CHECK (role IN
                        ('Requester', 'Approver', 'Procurement Officer', 'Receiver', 'Administrator')),
                    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
                );
                CREATE TABLE IF NOT EXISTS requisitions (
                    requisition_id INTEGER PRIMARY KEY,
                    number TEXT UNIQUE,
                    requester_id INTEGER NOT NULL REFERENCES users(user_id),
                    purpose TEXT NOT NULL,
                    department TEXT NOT NULL,
                    needed_by TEXT,
                    status TEXT NOT NULL CHECK (status IN
                        ('Draft', 'Submitted', 'Approved', 'Rejected', 'Sourcing', 'Ordered',
                         'PartiallyReceived', 'Received', 'Closed', 'Cancelled')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS requisition_items (
                    item_id INTEGER PRIMARY KEY,
                    requisition_id INTEGER NOT NULL REFERENCES requisitions(requisition_id),
                    description TEXT NOT NULL,
                    quantity REAL NOT NULL CHECK (quantity > 0),
                    unit TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id INTEGER PRIMARY KEY,
                    requisition_id INTEGER NOT NULL REFERENCES requisitions(requisition_id),
                    approver_id INTEGER NOT NULL REFERENCES users(user_id),
                    decision TEXT NOT NULL CHECK (decision IN ('Approved', 'Rejected')),
                    comment TEXT NOT NULL DEFAULT '',
                    decided_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS suppliers (
                    supplier_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    contact_email TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS quotations (
                    quote_id INTEGER PRIMARY KEY,
                    requisition_id INTEGER NOT NULL REFERENCES requisitions(requisition_id),
                    supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id),
                    reference TEXT NOT NULL,
                    quote_date TEXT NOT NULL,
                    valid_until TEXT,
                    currency TEXT NOT NULL DEFAULT 'INR',
                    quoted_total REAL NOT NULL CHECK (quoted_total >= 0),
                    selected INTEGER NOT NULL DEFAULT 0 CHECK (selected IN (0, 1)),
                    selection_rationale TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE (supplier_id, reference)
                );
                CREATE TABLE IF NOT EXISTS purchase_orders (
                    po_id INTEGER PRIMARY KEY,
                    number TEXT NOT NULL UNIQUE,
                    requisition_id INTEGER NOT NULL UNIQUE REFERENCES requisitions(requisition_id),
                    supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id),
                    quote_id INTEGER NOT NULL REFERENCES quotations(quote_id),
                    currency TEXT NOT NULL,
                    total_amount REAL NOT NULL CHECK (total_amount >= 0),
                    status TEXT NOT NULL CHECK (status IN
                        ('Issued', 'PartiallyReceived', 'Received', 'Cancelled')),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS po_items (
                    po_item_id INTEGER PRIMARY KEY,
                    po_id INTEGER NOT NULL REFERENCES purchase_orders(po_id),
                    description TEXT NOT NULL,
                    quantity REAL NOT NULL CHECK (quantity > 0),
                    unit TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS goods_receipts (
                    receipt_id INTEGER PRIMARY KEY,
                    po_id INTEGER NOT NULL REFERENCES purchase_orders(po_id),
                    received_at TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS goods_receipt_items (
                    receipt_item_id INTEGER PRIMARY KEY,
                    receipt_id INTEGER NOT NULL REFERENCES goods_receipts(receipt_id),
                    po_item_id INTEGER NOT NULL REFERENCES po_items(po_item_id),
                    quantity_received REAL NOT NULL CHECK (quantity_received > 0)
                );
                CREATE TABLE IF NOT EXISTS invoices (
                    invoice_id INTEGER PRIMARY KEY,
                    po_id INTEGER NOT NULL REFERENCES purchase_orders(po_id),
                    reference TEXT NOT NULL,
                    invoice_date TEXT NOT NULL,
                    amount REAL NOT NULL CHECK (amount >= 0),
                    due_date TEXT,
                    payment_status TEXT NOT NULL CHECK (payment_status IN
                        ('Unmatched', 'Pending', 'PartiallyPaid', 'Paid', 'Disputed')),
                    currency TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (po_id, reference)
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id INTEGER PRIMARY KEY,
                    actor_id INTEGER REFERENCES users(user_id),
                    action TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id INTEGER NOT NULL,
                    occurred_at TEXT NOT NULL,
                    summary TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                BEFORE UPDATE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'Audit events are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                BEFORE DELETE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'Audit events are append-only');
                END;
                """
            )
            for name, role in (
                ("Demo Requester", "Requester"),
                ("Demo Approver", "Approver"),
                ("Demo Procurement Officer", "Procurement Officer"),
                ("Demo Receiver", "Receiver"),
                ("Demo Administrator", "Administrator"),
            ):
                db.execute(
                    "INSERT OR IGNORE INTO users (display_name, role) VALUES (?, ?)",
                    (name, role),
                )

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def _require_text(value: str, label: str) -> str:
        result = str(value or "").strip()
        if not result:
            raise ValueError(f"{label} is required.")
        return result

    @staticmethod
    def _require_positive(value: float, label: str) -> float:
        try:
            result = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{label} must be a number greater than zero.") from error
        if not math.isfinite(result) or result <= 0:
            raise ValueError(f"{label} must be greater than zero.")
        return result

    @staticmethod
    def _require_nonnegative(value: float, label: str) -> float:
        try:
            result = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{label} must be a non-negative number.") from error
        if not math.isfinite(result) or result < 0:
            raise ValueError(f"{label} cannot be negative.")
        return result

    def _actor(
        self, db: sqlite3.Connection, actor_id: int, allowed_roles: Sequence[str]
    ) -> sqlite3.Row:
        actor = db.execute(
            "SELECT user_id, display_name, role FROM users WHERE user_id = ? AND active = 1",
            (actor_id,),
        ).fetchone()
        if actor is None:
            raise PermissionError("The selected user is inactive or does not exist.")
        if actor["role"] not in allowed_roles:
            raise PermissionError("Your selected role is not permitted to perform this action.")
        return actor

    def _audit(
        self,
        db: sqlite3.Connection,
        actor_id: int,
        action: str,
        entity_type: str,
        entity_id: int,
        summary: str,
    ) -> None:
        db.execute(
            """INSERT INTO audit_events
               (actor_id, action, entity_type, entity_id, occurred_at, summary)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (actor_id, action, entity_type, entity_id, self._now(), summary),
        )

    def users(self) -> list[sqlite3.Row]:
        with self._connection() as db:
            return db.execute(
                "SELECT user_id, display_name, role FROM users WHERE active = 1 ORDER BY role, display_name"
            ).fetchall()

    def create_requisition(
        self,
        requester_id: int,
        purpose: str,
        department: str,
        needed_by: str | None,
        items: Sequence[dict[str, object]],
    ) -> int:
        purpose = self._require_text(purpose, "Purpose")
        department = self._require_text(department, "Department")
        if not items:
            raise ValueError("Add at least one requisition item.")
        normalized_items = []
        for item in items:
            normalized_items.append(
                (
                    self._require_text(str(item.get("description", "")), "Item description"),
                    self._require_positive(item.get("quantity", 0), "Quantity"),
                    self._require_text(str(item.get("unit", "")), "Unit"),
                )
            )
        if needed_by:
            try:
                date.fromisoformat(needed_by)
            except ValueError as error:
                raise ValueError("Needed-by date must use YYYY-MM-DD format.") from error
        now = self._now()
        with self._connection() as db:
            self._actor(db, requester_id, ("Requester", "Administrator"))
            cursor = db.execute(
                """INSERT INTO requisitions
                   (requester_id, purpose, department, needed_by, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'Draft', ?, ?)""",
                (requester_id, purpose, department, needed_by or None, now, now),
            )
            requisition_id = int(cursor.lastrowid)
            db.executemany(
                """INSERT INTO requisition_items
                   (requisition_id, description, quantity, unit) VALUES (?, ?, ?, ?)""",
                [(requisition_id, *item) for item in normalized_items],
            )
            self._audit(db, requester_id, "REQUISITION_CREATED", "Requisition", requisition_id, purpose)
            return requisition_id

    def submit_requisition(self, requisition_id: int, requester_id: int) -> str:
        with self._connection() as db:
            actor = self._actor(db, requester_id, ("Requester", "Administrator"))
            request = db.execute(
                "SELECT * FROM requisitions WHERE requisition_id = ?", (requisition_id,)
            ).fetchone()
            if request is None:
                raise ValueError("Requisition not found.")
            if request["requester_id"] != requester_id and actor["role"] != "Administrator":
                raise PermissionError("Only the requester or an administrator can submit this request.")
            if request["status"] != "Draft":
                raise ValueError("Only draft requisitions can be submitted.")
            year = datetime.now().year
            prefix = f"PR-{year}-"
            sequence = db.execute(
                "SELECT COUNT(*) + 1 FROM requisitions WHERE number LIKE ?", (prefix + "%",)
            ).fetchone()[0]
            number = f"{prefix}{sequence:04d}"
            db.execute(
                "UPDATE requisitions SET number = ?, status = 'Submitted', updated_at = ? WHERE requisition_id = ?",
                (number, self._now(), requisition_id),
            )
            self._audit(db, requester_id, "REQUISITION_SUBMITTED", "Requisition", requisition_id, number)
            return number

    def decide_requisition(
        self, requisition_id: int, approver_id: int, decision: str, comment: str = ""
    ) -> None:
        if decision not in ("Approved", "Rejected"):
            raise ValueError("Decision must be Approved or Rejected.")
        comment = str(comment or "").strip()
        if decision == "Rejected" and not comment:
            raise ValueError("A rejection reason is required.")
        with self._connection() as db:
            self._actor(db, approver_id, ("Approver", "Administrator"))
            request = db.execute(
                "SELECT status FROM requisitions WHERE requisition_id = ?", (requisition_id,)
            ).fetchone()
            if request is None:
                raise ValueError("Requisition not found.")
            if request["status"] != "Submitted":
                raise ValueError("Only submitted requisitions can be approved or rejected.")
            now = self._now()
            db.execute(
                """INSERT INTO approvals
                   (requisition_id, approver_id, decision, comment, decided_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (requisition_id, approver_id, decision, comment, now),
            )
            db.execute(
                "UPDATE requisitions SET status = ?, updated_at = ? WHERE requisition_id = ?",
                (decision, now, requisition_id),
            )
            self._audit(
                db, approver_id, f"REQUISITION_{decision.upper()}", "Requisition",
                requisition_id, comment
            )

    def add_supplier(
        self, actor_id: int, name: str, contact_email: str = "", phone: str = ""
    ) -> int:
        name = self._require_text(name, "Supplier name")
        now = self._now()
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            try:
                cursor = db.execute(
                    "INSERT INTO suppliers (name, contact_email, phone, created_at) VALUES (?, ?, ?, ?)",
                    (name, contact_email.strip(), phone.strip(), now),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("A supplier with this name already exists.") from error
            supplier_id = int(cursor.lastrowid)
            self._audit(db, actor_id, "SUPPLIER_CREATED", "Supplier", supplier_id, name)
            return supplier_id

    def update_supplier(
        self,
        actor_id: int,
        supplier_id: int,
        name: str,
        contact_email: str = "",
        phone: str = "",
    ) -> None:
        name = self._require_text(name, "Supplier name")
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            if db.execute(
                "SELECT 1 FROM suppliers WHERE supplier_id = ?", (supplier_id,)
            ).fetchone() is None:
                raise ValueError("Supplier not found.")
            try:
                db.execute(
                    """UPDATE suppliers SET name = ?, contact_email = ?, phone = ?
                       WHERE supplier_id = ?""",
                    (name, contact_email.strip(), phone.strip(), supplier_id),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("A supplier with this name already exists.") from error
            self._audit(db, actor_id, "SUPPLIER_UPDATED", "Supplier", supplier_id, name)

    def deactivate_supplier(self, actor_id: int, supplier_id: int) -> None:
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            supplier = db.execute(
                "SELECT name, active FROM suppliers WHERE supplier_id = ?", (supplier_id,)
            ).fetchone()
            if supplier is None:
                raise ValueError("Supplier not found.")
            if not supplier["active"]:
                return
            db.execute("UPDATE suppliers SET active = 0 WHERE supplier_id = ?", (supplier_id,))
            self._audit(db, actor_id, "SUPPLIER_DEACTIVATED", "Supplier", supplier_id, supplier["name"])

    def create_quotation(
        self,
        actor_id: int,
        requisition_id: int,
        supplier_id: int,
        reference: str,
        quote_date: str,
        valid_until: str | None,
        currency: str,
        quoted_total: float,
    ) -> int:
        reference = self._require_text(reference, "Quotation reference")
        currency = self._require_text(currency, "Currency").upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("Currency must be a three-letter code, such as INR.")
        quoted_total = self._require_nonnegative(quoted_total, "Quotation total")
        for label, value in (("Quotation date", quote_date), ("Validity date", valid_until)):
            if value:
                try:
                    date.fromisoformat(value)
                except ValueError as error:
                    raise ValueError(f"{label} must use YYYY-MM-DD format.") from error
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            request = db.execute(
                "SELECT status FROM requisitions WHERE requisition_id = ?", (requisition_id,)
            ).fetchone()
            supplier = db.execute(
                "SELECT active FROM suppliers WHERE supplier_id = ?", (supplier_id,)
            ).fetchone()
            if request is None or request["status"] != "Approved":
                raise ValueError("Quotations can only be recorded for approved requisitions.")
            if supplier is None or not supplier["active"]:
                raise ValueError("Select an active supplier.")
            try:
                cursor = db.execute(
                    """INSERT INTO quotations
                       (requisition_id, supplier_id, reference, quote_date, valid_until,
                        currency, quoted_total, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        requisition_id, supplier_id, reference, quote_date or date.today().isoformat(),
                        valid_until or None, currency, quoted_total, self._now()
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("This supplier already has a quotation with that reference.") from error
            quote_id = int(cursor.lastrowid)
            self._audit(db, actor_id, "QUOTATION_CREATED", "Quotation", quote_id, reference)
            return quote_id

    def select_quotation(self, actor_id: int, quote_id: int, rationale: str) -> None:
        rationale = self._require_text(rationale, "Selection rationale")
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            quote = db.execute(
                "SELECT requisition_id FROM quotations WHERE quote_id = ?", (quote_id,)
            ).fetchone()
            if quote is None:
                raise ValueError("Quotation not found.")
            request = db.execute(
                "SELECT status FROM requisitions WHERE requisition_id = ?",
                (quote["requisition_id"],),
            ).fetchone()
            if request["status"] != "Approved":
                raise ValueError("Only quotations for approved requisitions can be selected.")
            db.execute(
                "UPDATE quotations SET selected = 0, selection_rationale = '' WHERE requisition_id = ?",
                (quote["requisition_id"],),
            )
            db.execute(
                "UPDATE quotations SET selected = 1, selection_rationale = ? WHERE quote_id = ?",
                (rationale, quote_id),
            )
            db.execute(
                "UPDATE requisitions SET status = 'Sourcing', updated_at = ? WHERE requisition_id = ?",
                (self._now(), quote["requisition_id"]),
            )
            self._audit(db, actor_id, "SUPPLIER_SELECTED", "Quotation", quote_id, rationale)

    def create_purchase_order(self, actor_id: int, requisition_id: int) -> str:
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            request = db.execute(
                "SELECT status FROM requisitions WHERE requisition_id = ?", (requisition_id,)
            ).fetchone()
            if request is None:
                raise ValueError("Requisition not found.")
            if request["status"] not in ("Approved", "Sourcing"):
                raise ValueError("A purchase order requires an approved requisition.")
            quote = db.execute(
                """SELECT q.quote_id, q.supplier_id, q.currency, q.quoted_total
                   FROM quotations q
                   WHERE q.requisition_id = ? AND q.selected = 1""",
                (requisition_id,),
            ).fetchone()
            if quote is None:
                raise ValueError("Select a supplier quotation before creating a purchase order.")
            if db.execute(
                "SELECT 1 FROM purchase_orders WHERE requisition_id = ?", (requisition_id,)
            ).fetchone():
                raise ValueError("A purchase order already exists for this requisition.")
            items = db.execute(
                """SELECT description, quantity, unit FROM requisition_items
                   WHERE requisition_id = ? ORDER BY item_id""",
                (requisition_id,),
            ).fetchall()
            year = datetime.now().year
            prefix = f"PO-{year}-"
            sequence = db.execute(
                "SELECT COUNT(*) + 1 FROM purchase_orders WHERE number LIKE ?", (prefix + "%",)
            ).fetchone()[0]
            number = f"{prefix}{sequence:04d}"
            cursor = db.execute(
                """INSERT INTO purchase_orders
                   (number, requisition_id, supplier_id, quote_id, currency, total_amount, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'Issued', ?)""",
                (
                    number, requisition_id, quote["supplier_id"], quote["quote_id"],
                    quote["currency"], quote["quoted_total"], self._now()
                ),
            )
            po_id = int(cursor.lastrowid)
            db.executemany(
                """INSERT INTO po_items (po_id, description, quantity, unit)
                   VALUES (?, ?, ?, ?)""",
                [(po_id, item["description"], item["quantity"], item["unit"]) for item in items],
            )
            db.execute(
                "UPDATE requisitions SET status = 'Ordered', updated_at = ? WHERE requisition_id = ?",
                (self._now(), requisition_id),
            )
            self._audit(db, actor_id, "PURCHASE_ORDER_CREATED", "PurchaseOrder", po_id, number)
            return number

    def record_receipt(
        self,
        actor_id: int,
        po_id: int,
        received_items: Sequence[dict[str, object]],
        notes: str = "",
    ) -> int:
        if not received_items:
            raise ValueError("Enter at least one received item quantity.")
        normalized: dict[int, float] = {}
        for item in received_items:
            po_item_id = int(item["po_item_id"])
            quantity = self._require_positive(item.get("quantity", 0), "Received quantity")
            normalized[po_item_id] = normalized.get(po_item_id, 0) + quantity
        with self._connection() as db:
            self._actor(db, actor_id, ("Receiver", "Administrator"))
            order = db.execute(
                "SELECT status FROM purchase_orders WHERE po_id = ?", (po_id,)
            ).fetchone()
            if order is None:
                raise ValueError("Purchase order not found.")
            if order["status"] not in ("Issued", "PartiallyReceived"):
                raise ValueError("This purchase order cannot accept another receipt.")
            po_items = {
                row["po_item_id"]: row
                for row in db.execute(
                    "SELECT po_item_id, quantity FROM po_items WHERE po_id = ?", (po_id,)
                ).fetchall()
            }
            for po_item_id, quantity in normalized.items():
                po_item = po_items.get(po_item_id)
                if po_item is None:
                    raise ValueError("A received item does not belong to this purchase order.")
                already_received = db.execute(
                    """SELECT COALESCE(SUM(gri.quantity_received), 0)
                       FROM goods_receipt_items gri
                       JOIN goods_receipts gr ON gr.receipt_id = gri.receipt_id
                       WHERE gr.po_id = ? AND gri.po_item_id = ?""",
                    (po_id, po_item_id),
                ).fetchone()[0]
                if already_received + quantity > po_item["quantity"] + 1e-9:
                    raise ValueError("Received quantity cannot exceed the ordered quantity.")
            now = self._now()
            cursor = db.execute(
                "INSERT INTO goods_receipts (po_id, received_at, notes) VALUES (?, ?, ?)",
                (po_id, now, notes.strip()),
            )
            receipt_id = int(cursor.lastrowid)
            db.executemany(
                """INSERT INTO goods_receipt_items
                   (receipt_id, po_item_id, quantity_received) VALUES (?, ?, ?)""",
                [(receipt_id, po_item_id, quantity) for po_item_id, quantity in normalized.items()],
            )
            received_totals = db.execute(
                """SELECT pi.po_item_id, pi.quantity,
                          COALESCE(SUM(gri.quantity_received), 0) AS received
                   FROM po_items pi
                   LEFT JOIN goods_receipt_items gri ON gri.po_item_id = pi.po_item_id
                   LEFT JOIN goods_receipts gr ON gr.receipt_id = gri.receipt_id
                   WHERE pi.po_id = ? GROUP BY pi.po_item_id""",
                (po_id,),
            ).fetchall()
            fully_received = all(row["received"] >= row["quantity"] - 1e-9 for row in received_totals)
            new_status = "Received" if fully_received else "PartiallyReceived"
            db.execute("UPDATE purchase_orders SET status = ? WHERE po_id = ?", (new_status, po_id))
            requisition_id = db.execute(
                "SELECT requisition_id FROM purchase_orders WHERE po_id = ?", (po_id,)
            ).fetchone()[0]
            db.execute(
                "UPDATE requisitions SET status = ?, updated_at = ? WHERE requisition_id = ?",
                (new_status, now, requisition_id),
            )
            self._audit(db, actor_id, "GOODS_RECEIPT_RECORDED", "GoodsReceipt", receipt_id, notes.strip())
            return receipt_id

    def record_invoice(
        self,
        actor_id: int,
        po_id: int,
        reference: str,
        invoice_date: str,
        amount: float,
        due_date: str | None,
        payment_status: str,
    ) -> int:
        reference = self._require_text(reference, "Invoice reference")
        amount = self._require_nonnegative(amount, "Invoice amount")
        if payment_status not in INVOICE_STATUSES:
            raise ValueError("Choose a supported invoice/payment status.")
        for label, value in (("Invoice date", invoice_date), ("Due date", due_date)):
            if value:
                try:
                    date.fromisoformat(value)
                except ValueError as error:
                    raise ValueError(f"{label} must use YYYY-MM-DD format.") from error
        with self._connection() as db:
            self._actor(db, actor_id, ("Procurement Officer", "Administrator"))
            order = db.execute(
                "SELECT currency FROM purchase_orders WHERE po_id = ?", (po_id,)
            ).fetchone()
            if order is None:
                raise ValueError("Purchase order not found.")
            try:
                cursor = db.execute(
                    """INSERT INTO invoices
                       (po_id, reference, invoice_date, amount, due_date, payment_status,
                        currency, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        po_id, reference, invoice_date or date.today().isoformat(), amount,
                        due_date or None, payment_status, order["currency"], self._now()
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("This purchase order already has an invoice with that reference.") from error
            invoice_id = int(cursor.lastrowid)
            self._audit(db, actor_id, "INVOICE_RECORDED", "Invoice", invoice_id, reference)
            return invoice_id

    def requisitions(self, actor_id: int, search: str = "") -> list[sqlite3.Row]:
        pattern = f"%{search.strip()}%"
        with self._connection() as db:
            actor = self._actor(db, actor_id, ROLES)
            requester_filter = " AND r.requester_id = ?" if actor["role"] == "Requester" else ""
            params: tuple[object, ...] = (pattern, pattern, pattern, pattern)
            if requester_filter:
                params += (actor_id,)
            return db.execute(
                """SELECT r.*, u.display_name AS requester_name
                   FROM requisitions r JOIN users u ON u.user_id = r.requester_id
                   WHERE (r.number LIKE ? OR r.purpose LIKE ? OR r.department LIKE ? OR r.status LIKE ?)
                   """ + requester_filter + """
                   ORDER BY r.requisition_id DESC""",
                params,
            ).fetchall()

    def requisition_items(self, requisition_id: int) -> list[sqlite3.Row]:
        with self._connection() as db:
            return db.execute(
                "SELECT * FROM requisition_items WHERE requisition_id = ? ORDER BY item_id",
                (requisition_id,),
            ).fetchall()

    def suppliers(self, include_inactive: bool = False) -> list[sqlite3.Row]:
        with self._connection() as db:
            where = "" if include_inactive else "WHERE active = 1"
            return db.execute(
                f"SELECT * FROM suppliers {where} ORDER BY name"
            ).fetchall()

    def quotations(self, requisition_id: int | None = None) -> list[sqlite3.Row]:
        with self._connection() as db:
            where = "WHERE q.requisition_id = ?" if requisition_id is not None else ""
            params = (requisition_id,) if requisition_id is not None else ()
            return db.execute(
                f"""SELECT q.*, s.name AS supplier_name, r.number AS requisition_number
                    FROM quotations q JOIN suppliers s ON s.supplier_id = q.supplier_id
                    JOIN requisitions r ON r.requisition_id = q.requisition_id
                    {where} ORDER BY q.quote_id DESC""",
                params,
            ).fetchall()

    def purchase_orders(self) -> list[sqlite3.Row]:
        with self._connection() as db:
            return db.execute(
                """SELECT po.*, s.name AS supplier_name, r.number AS requisition_number
                   FROM purchase_orders po JOIN suppliers s ON s.supplier_id = po.supplier_id
                   JOIN requisitions r ON r.requisition_id = po.requisition_id
                   ORDER BY po.po_id DESC"""
            ).fetchall()

    def po_items(self, po_id: int) -> list[sqlite3.Row]:
        with self._connection() as db:
            return db.execute(
                "SELECT * FROM po_items WHERE po_id = ? ORDER BY po_item_id", (po_id,)
            ).fetchall()

    def invoices(self) -> list[sqlite3.Row]:
        with self._connection() as db:
            return db.execute(
                """SELECT i.*, po.number AS po_number
                   FROM invoices i JOIN purchase_orders po ON po.po_id = i.po_id
                   ORDER BY i.invoice_id DESC"""
            ).fetchall()

    def audit_events(self, limit: int = 100) -> list[sqlite3.Row]:
        with self._connection() as db:
            return db.execute(
                """SELECT a.*, u.display_name AS actor_name
                   FROM audit_events a LEFT JOIN users u ON u.user_id = a.actor_id
                   ORDER BY a.event_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()

    def dashboard_counts(self) -> dict[str, int]:
        with self._connection() as db:
            counts = {}
            for key, query in {
                "Open requisitions": "SELECT COUNT(*) FROM requisitions WHERE status IN ('Submitted','Approved','Sourcing')",
                "Purchase orders": "SELECT COUNT(*) FROM purchase_orders",
                "Pending receipts": "SELECT COUNT(*) FROM purchase_orders WHERE status IN ('Issued','PartiallyReceived')",
                "Open invoices": "SELECT COUNT(*) FROM invoices WHERE payment_status IN ('Unmatched','Pending','PartiallyPaid','Disputed')",
            }.items():
                counts[key] = int(db.execute(query).fetchone()[0])
            return counts

    def export_requisitions_csv(self, actor_id: int, destination: str | Path) -> None:
        with self._connection() as db:
            actor = self._actor(db, actor_id, ROLES)
            requester_filter = "WHERE r.requester_id = ?" if actor["role"] == "Requester" else ""
            rows = db.execute(
                """SELECT r.number, r.purpose, r.department, r.needed_by, r.status,
                          r.created_at, u.display_name AS requester,
                          ri.description AS item, ri.quantity, ri.unit
                   FROM requisitions r JOIN users u ON u.user_id = r.requester_id
                   JOIN requisition_items ri ON ri.requisition_id = r.requisition_id
                   """ + requester_filter + """
                   ORDER BY r.requisition_id, ri.item_id""",
                (actor_id,) if requester_filter else (),
            ).fetchall()
        with Path(destination).open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(
                ["Requisition", "Purpose", "Department", "Needed By", "Status",
                 "Created At", "Requester", "Item", "Quantity", "Unit"]
            )
            writer.writerows([tuple(row) for row in rows])

    def export_purchase_order_html(self, po_id: int, destination: str | Path) -> None:
        with self._connection() as db:
            order = db.execute(
                """SELECT po.*, s.name AS supplier_name, s.contact_email, s.phone,
                          r.number AS requisition_number, r.purpose, r.department
                   FROM purchase_orders po
                   JOIN suppliers s ON s.supplier_id = po.supplier_id
                   JOIN requisitions r ON r.requisition_id = po.requisition_id
                   WHERE po.po_id = ?""",
                (po_id,),
            ).fetchone()
            if order is None:
                raise ValueError("Purchase order not found.")
            items = db.execute(
                "SELECT description, quantity, unit FROM po_items WHERE po_id = ? ORDER BY po_item_id",
                (po_id,),
            ).fetchall()
        item_rows = "".join(
            "<tr><td>{}</td><td>{:g}</td><td>{}</td></tr>".format(
                html.escape(row["description"]), row["quantity"], html.escape(row["unit"])
            )
            for row in items
        )
        content = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>{html.escape(order['number'])}</title>
<style>
body{{font:15px Arial,sans-serif;max-width:850px;margin:40px auto;color:#17263c}}
h1{{color:#17365d}}table{{border-collapse:collapse;width:100%;margin-top:24px}}
th,td{{border:1px solid #ccd4df;padding:10px;text-align:left}}th{{background:#edf2f8}}
.notice{{margin-top:36px;padding:12px;background:#fff5da;border:1px solid #ebd38e}}
@media print{{button{{display:none}}body{{margin:12mm}}}}
</style>
<body><button onclick="window.print()">Print / Save as PDF</button>
<h1>Purchase Order</h1>
<p><b>PO number:</b> {html.escape(order['number'])}<br>
<b>Status:</b> {html.escape(order['status'])}<br>
<b>Created:</b> {html.escape(order['created_at'][:10])}<br>
<b>Requisition:</b> {html.escape(order['requisition_number'])}</p>
<h2>Supplier</h2><p>{html.escape(order['supplier_name'])}<br>
{html.escape(order['contact_email'])}<br>{html.escape(order['phone'])}</p>
<h2>Request</h2><p>{html.escape(order['purpose'])}<br>{html.escape(order['department'])}</p>
<table><thead><tr><th>Item</th><th>Quantity</th><th>Unit</th></tr></thead>
<tbody>{item_rows}</tbody></table>
<p><b>Quotation total:</b> {html.escape(order['currency'])} {order['total_amount']:,.2f}</p>
<p class="notice">Prototype record for demonstration. Confirm organizational terms, taxes, and authorization before any real purchase. This system does not execute payments.</p>
</body></html>"""
        Path(destination).write_text(content, encoding="utf-8")

    def backup_to(self, actor_id: int, destination: str | Path) -> None:
        destination = Path(destination)
        if destination.resolve() == self.database_path.resolve():
            raise ValueError("Choose a backup file path different from the active database.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            self._actor(db, actor_id, ("Administrator",))
        with closing(sqlite3.connect(self.database_path)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)


def default_database_path() -> Path:
    """Return a writable per-user data path on Windows, Linux, and macOS."""
    import os

    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    if base:
        return Path(base) / "ProcurementManagementSystem" / "procurement.sqlite3"
    return Path.home() / ".local" / "share" / "ProcurementManagementSystem" / "procurement.sqlite3"
