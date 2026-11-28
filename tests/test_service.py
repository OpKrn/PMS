import csv
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from procurement.service import ProcurementService


class ProcurementServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "procurement.sqlite3"
        self.service = ProcurementService(self.database_path)
        users = self.service.users()
        self.users_by_role = {user["role"]: user["user_id"] for user in users}
        self.requester = self.users_by_role["Requester"]
        self.approver = self.users_by_role["Approver"]
        self.procurement = self.users_by_role["Procurement Officer"]
        self.receiver = self.users_by_role["Receiver"]
        self.administrator = self.users_by_role["Administrator"]

    def create_submitted_requisition(self):
        requisition_id = self.service.create_requisition(
            self.requester,
            "Replace lab chairs",
            "Computer Science",
            None,
            [{"description": "Ergonomic chair", "quantity": 5, "unit": "each"}],
        )
        number = self.service.submit_requisition(requisition_id, self.requester)
        return requisition_id, number

    def test_submit_assigns_number_and_validates_requisition(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            self.service.create_requisition(self.requester, "Purpose", "Dept", None, [])
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            self.service.create_requisition(
                self.requester,
                "Purpose",
                "Dept",
                None,
                [{"description": "Item", "quantity": 0, "unit": "each"}],
            )
        for invalid_quantity in ("nan", "inf"):
            with self.assertRaisesRegex(ValueError, "greater than zero"):
                self.service.create_requisition(
                    self.requester,
                    "Purpose",
                    "Dept",
                    None,
                    [{"description": "Item", "quantity": invalid_quantity, "unit": "each"}],
                )
        requisition_id, number = self.create_submitted_requisition()
        self.assertRegex(number, r"^PR-\d{4}-\d{4}$")
        self.assertEqual(self.service.requisitions(self.requester)[0]["status"], "Submitted")
        with self.assertRaisesRegex(ValueError, "Only draft"):
            self.service.submit_requisition(requisition_id, self.requester)

    def test_rejection_requires_a_reason_and_records_decision(self):
        requisition_id, _ = self.create_submitted_requisition()
        with self.assertRaisesRegex(ValueError, "reason is required"):
            self.service.decide_requisition(requisition_id, self.approver, "Rejected")
        self.service.decide_requisition(
            requisition_id, self.approver, "Rejected", "Budget not approved"
        )
        self.assertEqual(self.service.requisitions(self.requester)[0]["status"], "Rejected")
        with self.assertRaisesRegex(ValueError, "Only submitted"):
            self.service.decide_requisition(requisition_id, self.approver, "Approved")

    def test_purchase_workflow_supports_partial_receipts_and_invoice_recordkeeping(self):
        requisition_id, _ = self.create_submitted_requisition()
        with self.assertRaisesRegex(ValueError, "approved requisitions"):
            self.service.create_quotation(
                self.procurement, requisition_id, 1, "Q-1", "2026-11-29", None, "INR", 5000
            )
        self.service.decide_requisition(requisition_id, self.approver, "Approved", "Approved")
        supplier_id = self.service.add_supplier(
            self.procurement, "Campus Supplies", "sales@example.test", "1234567890"
        )
        quote_id = self.service.create_quotation(
            self.procurement,
            requisition_id,
            supplier_id,
            "Q-001",
            "2026-11-29",
            "2026-12-29",
            "INR",
            5000,
        )
        with self.assertRaisesRegex(ValueError, "Selection rationale"):
            self.service.select_quotation(self.procurement, quote_id, "")
        self.service.select_quotation(self.procurement, quote_id, "Best compliant delivery date")
        po_number = self.service.create_purchase_order(self.procurement, requisition_id)
        self.assertRegex(po_number, r"^PO-\d{4}-\d{4}$")
        order = self.service.purchase_orders()[0]
        po_item = self.service.po_items(order["po_id"])[0]
        receipt_id = self.service.record_receipt(
            self.receiver,
            order["po_id"],
            [{"po_item_id": po_item["po_item_id"], "quantity": 2}],
            "First delivery",
        )
        self.assertGreater(receipt_id, 0)
        self.assertEqual(self.service.purchase_orders()[0]["status"], "PartiallyReceived")
        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            self.service.record_receipt(
                self.receiver,
                order["po_id"],
                [{"po_item_id": po_item["po_item_id"], "quantity": 4}],
            )
        self.service.record_receipt(
            self.receiver,
            order["po_id"],
            [{"po_item_id": po_item["po_item_id"], "quantity": 3}],
        )
        self.assertEqual(self.service.purchase_orders()[0]["status"], "Received")
        invoice_id = self.service.record_invoice(
            self.procurement,
            order["po_id"],
            "INV-001",
            "2026-11-29",
            5000,
            "2026-12-29",
            "Pending",
        )
        self.assertGreater(invoice_id, 0)
        self.assertEqual(self.service.invoices()[0]["payment_status"], "Pending")
        self.assertEqual(self.service.dashboard_counts()["Open invoices"], 1)

    def test_role_permissions_and_append_only_audit(self):
        requisition_id, _ = self.create_submitted_requisition()
        with self.assertRaises(PermissionError):
            self.service.decide_requisition(requisition_id, self.requester, "Approved")
        audit_id = self.service.audit_events()[0]["event_id"]
        with self.assertRaises(PermissionError):
            self.service.backup_to(self.requester, Path(self.temp_dir.name) / "forbidden.sqlite3")
        with closing(sqlite3.connect(self.database_path)) as db:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                db.execute("DELETE FROM audit_events WHERE event_id = ?", (audit_id,))

    def test_csv_export_and_database_backup(self):
        self.create_submitted_requisition()
        csv_path = Path(self.temp_dir.name) / "export.csv"
        backup_path = Path(self.temp_dir.name) / "backup.sqlite3"
        self.service.export_requisitions_csv(self.requester, csv_path)
        self.service.backup_to(self.administrator, backup_path)
        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file))
        self.assertEqual(rows[0][0], "Requisition")
        self.assertEqual(rows[1][1], "Replace lab chairs")
        with closing(sqlite3.connect(backup_path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM requisitions").fetchone()[0], 1)

    def test_purchase_order_document_escapes_supplier_and_item_text(self):
        requisition_id, _ = self.create_submitted_requisition()
        self.service.decide_requisition(requisition_id, self.approver, "Approved", "Approved")
        supplier_id = self.service.add_supplier(self.procurement, "<Campus & Co>")
        quote_id = self.service.create_quotation(
            self.procurement, requisition_id, supplier_id, "Q-HTML", "2026-11-29", None, "INR", 500
        )
        self.service.select_quotation(self.procurement, quote_id, "Valid supplier")
        self.service.create_purchase_order(self.procurement, requisition_id)
        order = self.service.purchase_orders()[0]
        document = Path(self.temp_dir.name) / "po.html"
        self.service.export_purchase_order_html(order["po_id"], document)
        content = document.read_text(encoding="utf-8")
        self.assertIn("&lt;Campus &amp; Co&gt;", content)
        self.assertIn("Ergonomic chair", content)

    def test_supplier_update_is_role_checked_and_audited(self):
        supplier_id = self.service.add_supplier(self.procurement, "Supply One")
        self.service.update_supplier(
            self.procurement, supplier_id, "Supply One Ltd", "contact@example.test", "123"
        )
        supplier = self.service.suppliers()[0]
        self.assertEqual(supplier["name"], "Supply One Ltd")
        self.assertEqual(supplier["contact_email"], "contact@example.test")
        self.assertEqual(self.service.audit_events()[0]["action"], "SUPPLIER_UPDATED")
        with self.assertRaises(PermissionError):
            self.service.update_supplier(self.requester, supplier_id, "Forbidden")


if __name__ == "__main__":
    unittest.main()
