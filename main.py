from __future__ import annotations

import sqlite3
import tkinter as tk
from datetime import date
import math
from tkinter import filedialog, messagebox, simpledialog, ttk

from procurement.service import INVOICE_STATUSES, ProcurementService, default_database_path


class ProcurementApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Procurement Management System")
        self.geometry("1180x760")
        self.minsize(1000, 650)
        self.configure(background="#f3f5f8")
        self.service = ProcurementService(default_database_path())
        self.actor_id: int | None = None
        self._configure_style()
        self._build_header()
        self._build_tabs()
        self.refresh_all()

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background="#f3f5f8")
        style.configure("Card.TFrame", background="#ffffff", relief="solid", borderwidth=1)
        style.configure("TLabel", background="#f3f5f8", foreground="#17263c", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 21, "bold"), foreground="#17365d")
        style.configure("Subtle.TLabel", foreground="#5c6b7c")
        style.configure("CardValue.TLabel", background="#ffffff", font=("Segoe UI", 22, "bold"), foreground="#17365d")
        style.configure("CardTitle.TLabel", background="#ffffff", foreground="#526174")
        style.configure("TButton", font=("Segoe UI", 9), padding=(10, 7))
        style.configure("Primary.TButton", background="#17365d", foreground="#ffffff")
        style.map("Primary.TButton", background=[("active", "#244b78")])
        style.configure("Treeview", rowheight=27, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        style.configure("TNotebook.Tab", padding=(14, 8), font=("Segoe UI", 9, "bold"))

    def _build_header(self) -> None:
        header = ttk.Frame(self, padding=(22, 16, 22, 12))
        header.pack(fill="x")
        ttk.Label(header, text="Procurement Management System", style="Title.TLabel").pack(side="left")
        self.actor_label = tk.StringVar()
        ttk.Label(header, text="Demo role (login excluded):").pack(side="right", padx=(14, 6))
        self.actor_picker = ttk.Combobox(header, textvariable=self.actor_label, state="readonly", width=30)
        self.actor_picker.pack(side="right")
        self.actor_picker.bind("<<ComboboxSelected>>", self._change_actor)
        self.actor_by_label: dict[str, int] = {}
        self._load_actors()
        ttk.Label(
            self,
            text=f"Local database · Offline-ready · Data file: {default_database_path()}",
            style="Subtle.TLabel",
            padding=(22, 0, 22, 10),
        ).pack(anchor="w")

    def _load_actors(self) -> None:
        users = self.service.users()
        self.actor_by_label = {
            f"{user['display_name']} — {user['role']}": int(user["user_id"]) for user in users
        }
        values = list(self.actor_by_label)
        self.actor_picker["values"] = values
        if values:
            default_actor = next((value for value in values if "Demo Requester" in value), values[0])
            self.actor_picker.set(default_actor)
            self.actor_id = self.actor_by_label[default_actor]

    def _change_actor(self, _event: tk.Event | None = None) -> None:
        self.actor_id = self.actor_by_label.get(self.actor_label.get())
        self.refresh_all()

    def _build_tabs(self) -> None:
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        self.dashboard_tab = ttk.Frame(self.tabs, padding=18)
        self.requisitions_tab = ttk.Frame(self.tabs, padding=18)
        self.procurement_tab = ttk.Frame(self.tabs, padding=18)
        self.receiving_tab = ttk.Frame(self.tabs, padding=18)
        self.reports_tab = ttk.Frame(self.tabs, padding=18)
        self.tabs.add(self.dashboard_tab, text="Dashboard")
        self.tabs.add(self.requisitions_tab, text="Requisitions")
        self.tabs.add(self.procurement_tab, text="Suppliers & Quotes")
        self.tabs.add(self.receiving_tab, text="Orders & Invoices")
        self.tabs.add(self.reports_tab, text="Reports & Backup")
        self._build_dashboard()
        self._build_requisitions()
        self._build_procurement()
        self._build_receiving()
        self._build_reports()

    def _build_dashboard(self) -> None:
        ttk.Label(self.dashboard_tab, text="Workflow overview", style="Title.TLabel").pack(anchor="w")
        cards = ttk.Frame(self.dashboard_tab)
        cards.pack(fill="x", pady=(14, 20))
        self.dashboard_values: dict[str, tk.StringVar] = {}
        for title in ("Open requisitions", "Purchase orders", "Pending receipts", "Open invoices"):
            card = ttk.Frame(cards, style="Card.TFrame", padding=(16, 12))
            card.pack(side="left", fill="x", expand=True, padx=(0, 10))
            ttk.Label(card, text=title, style="CardTitle.TLabel").pack(anchor="w")
            value = tk.StringVar(value="0")
            self.dashboard_values[title] = value
            ttk.Label(card, textvariable=value, style="CardValue.TLabel").pack(anchor="w", pady=(5, 0))
        ttk.Label(self.dashboard_tab, text="Recent activity", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.audit_tree = self._tree(
            self.dashboard_tab,
            ("time", "actor", "action", "record", "summary"),
            ("Time", "Actor", "Action", "Record", "Details"),
            (165, 165, 220, 130, 390),
            height=12,
        )
        ttk.Label(
            self.dashboard_tab,
            text="Demo roles are selectable for demonstration. The prototype does not store passwords or move money.",
            style="Subtle.TLabel",
        ).pack(anchor="w", pady=(12, 0))

    def _build_requisitions(self) -> None:
        ttk.Label(self.requisitions_tab, text="Purchase requisitions", style="Title.TLabel").pack(anchor="w")
        toolbar = ttk.Frame(self.requisitions_tab)
        toolbar.pack(fill="x", pady=12)
        self.req_search = tk.StringVar()
        ttk.Entry(toolbar, textvariable=self.req_search, width=30).pack(side="left")
        ttk.Button(toolbar, text="Search", command=self.refresh_requisitions).pack(side="left", padx=6)
        ttk.Button(toolbar, text="New requisition", style="Primary.TButton", command=self._new_requisition).pack(side="left", padx=(10, 4))
        ttk.Button(toolbar, text="Submit selected", command=self._submit_requisition).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Approve", command=lambda: self._decide_requisition("Approved")).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Reject", command=lambda: self._decide_requisition("Rejected")).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Refresh", command=self.refresh_requisitions).pack(side="right")
        self.req_tree = self._tree(
            self.requisitions_tab,
            ("id", "number", "purpose", "department", "requester", "needed", "status"),
            ("ID", "Requisition", "Purpose", "Department", "Requester", "Needed By", "Status"),
            (50, 125, 240, 150, 150, 110, 150),
        )
        self._status_hint(
            self.requisitions_tab,
            "Create draft → submit → approver decision → supplier quotes → PO → receiving → invoice status.",
        )

    def _build_procurement(self) -> None:
        ttk.Label(self.procurement_tab, text="Suppliers and quotations", style="Title.TLabel").pack(anchor="w")
        supplier_bar = ttk.Frame(self.procurement_tab)
        supplier_bar.pack(fill="x", pady=(12, 6))
        ttk.Label(supplier_bar, text="Supplier directory", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(supplier_bar, text="Add supplier", command=self._add_supplier).pack(side="right")
        ttk.Button(supplier_bar, text="Edit selected", command=self._edit_supplier).pack(side="right", padx=6)
        ttk.Button(supplier_bar, text="Deactivate selected", command=self._deactivate_supplier).pack(side="right", padx=6)
        self.supplier_tree = self._tree(
            self.procurement_tab,
            ("id", "name", "email", "phone", "active"),
            ("ID", "Supplier", "Email", "Phone", "Active"),
            (55, 260, 260, 170, 80),
            height=6,
            expand=False,
        )
        quote_bar = ttk.Frame(self.procurement_tab)
        quote_bar.pack(fill="x", pady=(3, 6))
        ttk.Label(quote_bar, text="Quotation comparison", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(quote_bar, text="Record quotation", command=self._add_quotation).pack(side="right")
        ttk.Button(quote_bar, text="Select supplier", command=self._select_quotation).pack(side="right", padx=6)
        ttk.Button(quote_bar, text="Create PO", style="Primary.TButton", command=self._create_po).pack(side="right", padx=6)
        self.quote_tree = self._tree(
            self.procurement_tab,
            ("id", "requisition", "supplier", "reference", "currency", "total", "selected"),
            ("ID", "Requisition", "Supplier", "Quote Ref", "Currency", "Total", "Selected"),
            (50, 130, 190, 130, 90, 120, 80),
            height=8,
        )

    def _build_receiving(self) -> None:
        ttk.Label(self.receiving_tab, text="Purchase orders, receiving, and invoices", style="Title.TLabel").pack(anchor="w")
        po_bar = ttk.Frame(self.receiving_tab)
        po_bar.pack(fill="x", pady=(12, 6))
        ttk.Label(po_bar, text="Purchase orders", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(po_bar, text="Record receipt", command=self._record_receipt).pack(side="right")
        ttk.Button(po_bar, text="Export selected PO", command=self._export_po).pack(side="right", padx=6)
        self.po_tree = self._tree(
            self.receiving_tab,
            ("id", "number", "requisition", "supplier", "currency", "total", "status"),
            ("ID", "PO Number", "Requisition", "Supplier", "Currency", "Total", "Status"),
            (50, 125, 140, 200, 90, 120, 150),
            height=8,
            expand=False,
        )
        invoice_bar = ttk.Frame(self.receiving_tab)
        invoice_bar.pack(fill="x", pady=(16, 6))
        ttk.Label(invoice_bar, text="Invoices and payment status (recordkeeping only)", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(invoice_bar, text="Record invoice", command=self._record_invoice).pack(side="right")
        self.invoice_tree = self._tree(
            self.receiving_tab,
            ("id", "po", "reference", "date", "amount", "currency", "status"),
            ("ID", "PO Number", "Invoice Ref", "Invoice Date", "Amount", "Currency", "Status"),
            (50, 125, 150, 120, 120, 90, 150),
            height=6,
        )

    def _build_reports(self) -> None:
        ttk.Label(self.reports_tab, text="Reports and local backup", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self.reports_tab,
            text="Export the requisition register as CSV or create a SQLite backup. Google Form and Excel imports "
            "remain pending until you provide the source files and field mappings.",
            style="Subtle.TLabel",
        ).pack(anchor="w", pady=(7, 16))
        actions = ttk.Frame(self.reports_tab)
        actions.pack(anchor="w")
        ttk.Button(actions, text="Export requisitions CSV", style="Primary.TButton", command=self._export_csv).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Create database backup", command=self._backup).pack(side="left")
        ttk.Separator(self.reports_tab).pack(fill="x", pady=18)
        ttk.Label(self.reports_tab, text="Audit trail", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.report_audit_tree = self._tree(
            self.reports_tab,
            ("time", "actor", "action", "type", "id", "summary"),
            ("Time", "Actor", "Action", "Record Type", "Record ID", "Details"),
            (170, 160, 230, 120, 80, 330),
            height=14,
        )

    @staticmethod
    def _tree(parent, keys, headings, widths, height=14, expand=True):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=expand)
        tree = ttk.Treeview(frame, columns=keys, show="headings", height=height, selectmode="browse")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        for key, heading, width in zip(keys, headings, widths):
            tree.heading(key, text=heading)
            tree.column(key, width=width, minwidth=45, anchor="w")
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        tree._container = frame
        return tree

    @staticmethod
    def _status_hint(parent: ttk.Frame, text: str) -> None:
        ttk.Label(parent, text=text, style="Subtle.TLabel").pack(anchor="w", pady=(10, 0))

    def _selected_id(self, tree: ttk.Treeview) -> int | None:
        selected = tree.selection()
        if not selected:
            messagebox.showinfo("Select a record", "Select a row first.", parent=self)
            return None
        return int(tree.item(selected[0], "values")[0])

    def _run_action(self, action) -> bool:
        try:
            action()
        except (ValueError, OSError, sqlite3.Error) as error:
            messagebox.showerror("Could not complete action", str(error), parent=self)
            return False
        self.refresh_all()
        return True

    def refresh_all(self) -> None:
        for label, count in self.service.dashboard_counts().items():
            self.dashboard_values[label].set(str(count))
        self.refresh_requisitions()
        self.refresh_procurement()
        self.refresh_receiving()
        self.refresh_audit()

    @staticmethod
    def _replace_rows(tree: ttk.Treeview, rows) -> None:
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", values=tuple(row))

    def refresh_requisitions(self) -> None:
        rows = self.service.requisitions(self.actor_id, self.req_search.get())
        self._replace_rows(
            self.req_tree,
            [
                (
                    row["requisition_id"], row["number"] or "Draft", row["purpose"], row["department"],
                    row["requester_name"], row["needed_by"] or "—", row["status"]
                )
                for row in rows
            ],
        )

    def refresh_procurement(self) -> None:
        self._replace_rows(
            self.supplier_tree,
            [
                (r["supplier_id"], r["name"], r["contact_email"], r["phone"], "Yes" if r["active"] else "No")
                for r in self.service.suppliers(include_inactive=True)
            ],
        )
        self._replace_rows(
            self.quote_tree,
            [
                (
                    r["quote_id"], r["requisition_number"], r["supplier_name"], r["reference"],
                    r["currency"], f"{r['quoted_total']:,.2f}", "Yes" if r["selected"] else "No"
                )
                for r in self.service.quotations()
            ],
        )

    def refresh_receiving(self) -> None:
        self._replace_rows(
            self.po_tree,
            [
                (
                    r["po_id"], r["number"], r["requisition_number"], r["supplier_name"],
                    r["currency"], f"{r['total_amount']:,.2f}", r["status"]
                )
                for r in self.service.purchase_orders()
            ],
        )
        self._replace_rows(
            self.invoice_tree,
            [
                (
                    r["invoice_id"], r["po_number"], r["reference"], r["invoice_date"],
                    f"{r['amount']:,.2f}", r["currency"], r["payment_status"]
                )
                for r in self.service.invoices()
            ],
        )

    def refresh_audit(self) -> None:
        rows = self.service.audit_events(80)
        self._replace_rows(
            self.audit_tree,
            [
                (r["occurred_at"][:19].replace("T", " "), r["actor_name"] or "System",
                 r["action"], f"{r['entity_type']} #{r['entity_id']}", r["summary"])
                for r in rows
            ],
        )
        self._replace_rows(
            self.report_audit_tree,
            [
                (r["occurred_at"][:19].replace("T", " "), r["actor_name"] or "System",
                 r["action"], r["entity_type"], r["entity_id"], r["summary"])
                for r in rows
            ],
        )

    def _new_requisition(self) -> None:
        if self.actor_id is None:
            return
        actor = next((user for user in self.service.users() if user["user_id"] == self.actor_id), None)
        if actor is None or actor["role"] not in ("Requester", "Administrator"):
            messagebox.showerror(
                "Permission required",
                "Select the Requester or Administrator demo role to create a requisition.",
                parent=self,
            )
            return
        dialog = RequisitionDialog(self)
        self.wait_window(dialog)
        if dialog.result is None:
            return
        self._run_action(
            lambda: self.service.create_requisition(self.actor_id, *dialog.result)
        )

    def _submit_requisition(self) -> None:
        requisition_id = self._selected_id(self.req_tree)
        if requisition_id is None or self.actor_id is None:
            return
        self._run_action(lambda: self.service.submit_requisition(requisition_id, self.actor_id))

    def _decide_requisition(self, decision: str) -> None:
        requisition_id = self._selected_id(self.req_tree)
        if requisition_id is None or self.actor_id is None:
            return
        comment = ""
        if decision == "Rejected":
            comment = simpledialog.askstring("Rejection reason", "Enter a reason:", parent=self) or ""
        else:
            comment = simpledialog.askstring("Approval comment", "Optional comment:", parent=self) or ""
        self._run_action(
            lambda: self.service.decide_requisition(requisition_id, self.actor_id, decision, comment)
        )

    def _add_supplier(self) -> None:
        name = simpledialog.askstring("New supplier", "Supplier name:", parent=self)
        if name is None:
            return
        email = simpledialog.askstring("New supplier", "Contact email (optional):", parent=self) or ""
        phone = simpledialog.askstring("New supplier", "Phone (optional):", parent=self) or ""
        self._run_action(lambda: self.service.add_supplier(self.actor_id, name, email, phone))

    def _edit_supplier(self) -> None:
        supplier_id = self._selected_id(self.supplier_tree)
        if supplier_id is None:
            return
        supplier = next(
            (row for row in self.service.suppliers(include_inactive=True) if row["supplier_id"] == supplier_id),
            None,
        )
        if supplier is None:
            messagebox.showerror("Supplier", "Selected supplier was not found.", parent=self)
            return
        name = simpledialog.askstring("Edit supplier", "Supplier name:", initialvalue=supplier["name"], parent=self)
        if name is None:
            return
        email = simpledialog.askstring(
            "Edit supplier", "Contact email:", initialvalue=supplier["contact_email"], parent=self
        )
        if email is None:
            return
        phone = simpledialog.askstring(
            "Edit supplier", "Phone:", initialvalue=supplier["phone"], parent=self
        )
        if phone is None:
            return
        self._run_action(
            lambda: self.service.update_supplier(self.actor_id, supplier_id, name, email, phone)
        )

    def _deactivate_supplier(self) -> None:
        supplier_id = self._selected_id(self.supplier_tree)
        if supplier_id is None:
            return
        if not messagebox.askyesno(
            "Deactivate supplier",
            "This supplier will remain in historical records but cannot be used for new quotations. Continue?",
            parent=self,
        ):
            return
        self._run_action(lambda: self.service.deactivate_supplier(self.actor_id, supplier_id))

    def _add_quotation(self) -> None:
        approved = [r for r in self.service.requisitions(self.actor_id) if r["status"] == "Approved"]
        suppliers = self.service.suppliers()
        if not approved or not suppliers:
            messagebox.showinfo("Quotation", "You need an approved requisition and an active supplier first.", parent=self)
            return
        request = self._choose_value(
            "Choose requisition", [f"{r['requisition_id']} · {r['number']}" for r in approved]
        )
        supplier = self._choose_value(
            "Choose supplier", [f"{r['supplier_id']} · {r['name']}" for r in suppliers]
        )
        if not request or not supplier:
            return
        reference = simpledialog.askstring("Quotation", "Supplier quotation reference:", parent=self)
        if reference is None:
            return
        quote_date = simpledialog.askstring("Quotation", "Quotation date (YYYY-MM-DD):", initialvalue=date.today().isoformat(), parent=self)
        if quote_date is None:
            return
        valid_until = simpledialog.askstring("Quotation", "Valid until (YYYY-MM-DD, optional):", parent=self) or ""
        currency = simpledialog.askstring("Quotation", "Currency code:", initialvalue="INR", parent=self)
        if currency is None:
            return
        total = simpledialog.askfloat("Quotation", "Quoted total:", minvalue=0, parent=self)
        if total is None:
            return
        req_id = int(request.split("·")[0].strip())
        supplier_id = int(supplier.split("·")[0].strip())
        self._run_action(
            lambda: self.service.create_quotation(
                self.actor_id, req_id, supplier_id, reference, quote_date, valid_until,
                currency, total
            )
        )

    def _select_quotation(self) -> None:
        quote_id = self._selected_id(self.quote_tree)
        if quote_id is None:
            return
        rationale = simpledialog.askstring(
            "Supplier selection", "Record the selection rationale:", parent=self
        )
        if rationale is None:
            return
        self._run_action(lambda: self.service.select_quotation(self.actor_id, quote_id, rationale))

    def _create_po(self) -> None:
        requests = [
            row for row in self.service.requisitions(self.actor_id)
            if row["status"] in ("Approved", "Sourcing")
        ]
        if not requests:
            messagebox.showinfo("Create purchase order", "No approved requisitions are available.", parent=self)
            return
        selected = self._choose_value(
            "Create PO", [f"{r['requisition_id']} · {r['number']} — {r['purpose']}" for r in requests]
        )
        if not selected:
            return
        requisition_id = int(selected.split("·")[0].strip())
        self._run_action(lambda: self.service.create_purchase_order(self.actor_id, requisition_id))

    def _record_receipt(self) -> None:
        order_id = self._selected_id(self.po_tree)
        if order_id is None:
            return
        items = self.service.po_items(order_id)
        if not items:
            messagebox.showerror("Receipt", "The selected PO has no line items.", parent=self)
            return
        receive_items = []
        for item in items:
            quantity = simpledialog.askfloat(
                "Record receipt",
                f"{item['description']} — ordered {item['quantity']} {item['unit']}\n"
                "Quantity received in this delivery (0 to skip):",
                minvalue=0,
                parent=self,
            )
            if quantity is None:
                return
            if quantity > 0:
                receive_items.append({"po_item_id": item["po_item_id"], "quantity": quantity})
        notes = simpledialog.askstring("Receipt notes", "Discrepancies or condition notes (optional):", parent=self) or ""
        self._run_action(lambda: self.service.record_receipt(self.actor_id, order_id, receive_items, notes))

    def _export_po(self) -> None:
        order_id = self._selected_id(self.po_tree)
        if order_id is None:
            return
        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Export purchase order",
            defaultextension=".html",
            filetypes=[("HTML document", "*.html")],
            initialfile="purchase-order.html",
        )
        if not destination:
            return
        if self._run_action(lambda: self.service.export_purchase_order_html(order_id, destination)):
            messagebox.showinfo(
                "Purchase order exported",
                f"Open this HTML file in a browser to print or save as PDF:\n{destination}",
                parent=self,
            )

    def _record_invoice(self) -> None:
        order_id = self._selected_id(self.po_tree)
        if order_id is None:
            return
        orders = {r["po_id"]: r for r in self.service.purchase_orders()}
        order = orders[order_id]
        reference = simpledialog.askstring("Invoice", "Invoice reference:", parent=self)
        if reference is None:
            return
        invoice_date = simpledialog.askstring("Invoice", "Invoice date (YYYY-MM-DD):", initialvalue=date.today().isoformat(), parent=self)
        if invoice_date is None:
            return
        amount = simpledialog.askfloat("Invoice", f"Amount ({order['currency']}):", minvalue=0, parent=self)
        if amount is None:
            return
        due_date = simpledialog.askstring("Invoice", "Due date (YYYY-MM-DD, optional):", parent=self) or ""
        status = self._choose_value("Payment status", list(INVOICE_STATUSES))
        if status is None:
            return
        self._run_action(
            lambda: self.service.record_invoice(
                self.actor_id, order_id, reference, invoice_date, amount, due_date, status
            )
        )

    def _export_csv(self) -> None:
        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Export requisitions",
            defaultextension=".csv",
            filetypes=[("CSV file", "*.csv")],
            initialfile="requisitions.csv",
        )
        if not destination:
            return
        if self._run_action(
            lambda: self.service.export_requisitions_csv(self.actor_id, destination)
        ):
            messagebox.showinfo("Export complete", f"Saved report to:\n{destination}", parent=self)

    def _backup(self) -> None:
        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Create database backup",
            defaultextension=".sqlite3",
            filetypes=[("SQLite database", "*.sqlite3"), ("All files", "*.*")],
            initialfile="procurement-backup.sqlite3",
        )
        if not destination:
            return
        if self._run_action(lambda: self.service.backup_to(self.actor_id, destination)):
            messagebox.showinfo("Backup complete", f"Backup saved to:\n{destination}", parent=self)

    def _choose_value(self, title: str, values: list[str]) -> str | None:
        dialog = ChoiceDialog(self, title, values)
        self.wait_window(dialog)
        return dialog.result


class ChoiceDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, title: str, values: list[str]) -> None:
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.grab_set()
        self.result: str | None = None
        self.value = tk.StringVar()
        ttk.Label(self, text="Select an item:").pack(anchor="w", padx=16, pady=(16, 6))
        box = ttk.Combobox(self, textvariable=self.value, values=values, state="readonly", width=55)
        box.pack(padx=16, pady=4)
        if values:
            box.current(0)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=16, pady=16)
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Continue", style="Primary.TButton", command=self._accept).pack(side="right", padx=8)
        self.bind("<Return>", lambda _event: self._accept())

    def _accept(self) -> None:
        self.result = self.value.get() or None
        self.destroy()


class RequisitionDialog(tk.Toplevel):
    def __init__(self, parent: ProcurementApp) -> None:
        super().__init__(parent)
        self.title("New purchase requisition")
        self.geometry("760x530")
        self.transient(parent)
        self.grab_set()
        self.result = None
        self._build()

    def _build(self) -> None:
        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="New purchase requisition", style="Title.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 14))
        self.purpose = tk.StringVar()
        self.department = tk.StringVar()
        self.needed_by = tk.StringVar()
        ttk.Label(body, text="Purpose *").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Entry(body, textvariable=self.purpose, width=68).grid(row=1, column=1, columnspan=3, sticky="ew", pady=5)
        ttk.Label(body, text="Department *").grid(row=2, column=0, sticky="w", pady=5)
        ttk.Entry(body, textvariable=self.department, width=35).grid(row=2, column=1, sticky="ew", pady=5)
        ttk.Label(body, text="Needed by").grid(row=2, column=2, sticky="e", padx=(14, 5), pady=5)
        ttk.Entry(body, textvariable=self.needed_by, width=18).grid(row=2, column=3, sticky="ew", pady=5)
        ttk.Label(body, text="Items *").grid(row=3, column=0, sticky="nw", pady=(13, 5))
        self.items_frame = ttk.Frame(body)
        self.items_frame.grid(row=3, column=1, columnspan=3, sticky="ew", pady=(13, 5))
        self.item_rows: list[tuple[tk.StringVar, tk.StringVar, tk.StringVar, ttk.Frame]] = []
        headers = ttk.Frame(self.items_frame)
        headers.pack(fill="x")
        ttk.Label(headers, text="Description", width=40).pack(side="left")
        ttk.Label(headers, text="Quantity", width=12).pack(side="left", padx=5)
        ttk.Label(headers, text="Unit", width=12).pack(side="left")
        self.rows_container = ttk.Frame(self.items_frame)
        self.rows_container.pack(fill="x", pady=4)
        ttk.Button(body, text="Add item line", command=self._add_item_row).grid(row=4, column=1, sticky="w", pady=8)
        ttk.Label(
            body,
            text="Dates must use YYYY-MM-DD. Submission assigns the requisition number.",
            style="Subtle.TLabel",
        ).grid(row=5, column=1, columnspan=3, sticky="w", pady=(4, 12))
        actions = ttk.Frame(body)
        actions.grid(row=6, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(actions, text="Save draft", style="Primary.TButton", command=self._save).pack(side="right", padx=8)
        for col in range(4):
            body.columnconfigure(col, weight=1 if col in (1, 3) else 0)
        self._add_item_row()

    def _add_item_row(self) -> None:
        row = ttk.Frame(self.rows_container)
        row.pack(fill="x", pady=3)
        description = tk.StringVar()
        quantity = tk.StringVar(value="1")
        unit = tk.StringVar(value="each")
        ttk.Entry(row, textvariable=description).pack(side="left", fill="x", expand=True)
        ttk.Entry(row, textvariable=quantity, width=10).pack(side="left", padx=5)
        ttk.Entry(row, textvariable=unit, width=12).pack(side="left")
        ttk.Button(row, text="Remove", width=8, command=lambda: self._remove_item(row)).pack(side="left", padx=(5, 0))
        self.item_rows.append((description, quantity, unit, row))

    def _remove_item(self, frame: ttk.Frame) -> None:
        if len(self.item_rows) == 1:
            messagebox.showinfo("Item required", "A requisition must have at least one item.", parent=self)
            return
        frame.destroy()
        self.item_rows = [entry for entry in self.item_rows if entry[3] is not frame]

    def _save(self) -> None:
        if not self.purpose.get().strip() or not self.department.get().strip():
            messagebox.showerror("Required fields", "Purpose and department are required.", parent=self)
            return
        if self.needed_by.get().strip():
            try:
                date.fromisoformat(self.needed_by.get().strip())
            except ValueError:
                messagebox.showerror("Invalid date", "Use YYYY-MM-DD for the needed-by date.", parent=self)
                return
        items = [
            {"description": description.get(), "quantity": quantity.get(), "unit": unit.get()}
            for description, quantity, unit, _frame in self.item_rows
        ]
        if not items:
            messagebox.showerror("Item required", "Add at least one item.", parent=self)
            return
        for item in items:
            if not item["description"].strip() or not item["unit"].strip():
                messagebox.showerror("Required fields", "Each item needs a description and unit.", parent=self)
                return
            try:
                quantity = float(item["quantity"])
                if not math.isfinite(quantity) or quantity <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Invalid quantity", "Each quantity must be greater than zero.", parent=self)
                return
        self.result = (
            self.purpose.get(),
            self.department.get(),
            self.needed_by.get() or None,
            items,
        )
        self.destroy()


if __name__ == "__main__":
    ProcurementApp().mainloop()
