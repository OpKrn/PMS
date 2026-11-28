from __future__ import annotations

import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

from kivy.app import App
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT / "app"))

from procurement.service import INVOICE_STATUSES, ProcurementService  # noqa: E402


SECTIONS = ("Dashboard", "Requisitions", "Suppliers & Quotes", "Orders & Invoices", "Reports & Backup")


class PMSMobileApp(App):
    title = "Procurement Management System"

    def build(self):
        self.service = ProcurementService(Path(self.user_data_dir) / "procurement.sqlite3")
        self.export_dir = Path(self.user_data_dir) / "exports"
        self.users = self.service.users()
        self.actor_by_label = {
            f"{user['display_name']} — {user['role']}": int(user["user_id"])
            for user in self.users
        }
        self.actor_label = next(
            (label for label in self.actor_by_label if "Demo Requester" in label),
            next(iter(self.actor_by_label), ""),
        )
        self.actor_id = self.actor_by_label.get(self.actor_label)
        self.selected_requisition_id: int | None = None

        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        heading = Label(
            text="Procurement Management System",
            font_size="20sp",
            bold=True,
            size_hint_y=None,
            height=dp(42),
        )
        root.add_widget(heading)

        controls = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self.role_spinner = Spinner(
            text=self.actor_label,
            values=tuple(self.actor_by_label),
            size_hint_x=0.58,
        )
        self.role_spinner.bind(text=self._change_actor)
        self.section_spinner = Spinner(text=SECTIONS[0], values=SECTIONS, size_hint_x=0.42)
        self.section_spinner.bind(text=self._change_section)
        controls.add_widget(self.role_spinner)
        controls.add_widget(self.section_spinner)
        root.add_widget(controls)

        self.scroll = ScrollView(do_scroll_x=False)
        self.content = BoxLayout(
            orientation="vertical",
            spacing=dp(8),
            padding=(0, dp(4)),
            size_hint_y=None,
        )
        self.content.bind(minimum_height=self.content.setter("height"))
        self.scroll.add_widget(self.content)
        root.add_widget(self.scroll)
        self.render_section()
        return root

    def _change_actor(self, _spinner, label: str) -> None:
        self.actor_label = label
        self.actor_id = self.actor_by_label.get(label)
        self.selected_requisition_id = None
        self.render_section()

    def _change_section(self, _spinner, _section: str) -> None:
        self.render_section()

    def _label(self, text: str, *, size: int = 15, bold: bool = False) -> Label:
        label = Label(
            text=str(text),
            font_size=f"{size}sp",
            bold=bold,
            halign="left",
            valign="middle",
            size_hint_y=None,
        )
        label.bind(size=lambda widget, value: setattr(widget, "text_size", (value[0], None)))
        label.bind(texture_size=lambda widget, value: setattr(widget, "height", max(dp(38), value[1] + dp(12))))
        return label

    def _button(self, text: str, callback, *, height: int = 48) -> Button:
        button = Button(text=text, size_hint_y=None, height=dp(height))
        button.bind(on_release=callback)
        return button

    def _add_button_row(self, *buttons) -> None:
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
        for button in buttons:
            row.add_widget(button)
        self.content.add_widget(row)

    def render_section(self) -> None:
        if not hasattr(self, "content"):
            return
        self.content.clear_widgets()
        section = self.section_spinner.text if hasattr(self, "section_spinner") else SECTIONS[0]
        renderers = {
            "Dashboard": self._render_dashboard,
            "Requisitions": self._render_requisitions,
            "Suppliers & Quotes": self._render_procurement,
            "Orders & Invoices": self._render_orders,
            "Reports & Backup": self._render_reports,
        }
        renderers.get(section, self._render_dashboard)()

    def _render_dashboard(self) -> None:
        self.content.add_widget(self._label("Workflow overview", size=19, bold=True))
        for name, count in self.service.dashboard_counts().items():
            self.content.add_widget(self._label(f"{name}:  {count}", size=17, bold=True))
        self.content.add_widget(self._label("Recent activity", size=17, bold=True))
        events = self.service.audit_events(30)
        for event in events:
            self.content.add_widget(
                self._label(
                    f"{event['occurred_at'][:16].replace('T', ' ')} · "
                    f"{event['actor_name'] or 'System'} · {event['action']} · {event['summary']}"
                )
            )
        if not events:
            self.content.add_widget(self._label("No activity yet."))

    def _render_requisitions(self) -> None:
        self.content.add_widget(self._label("Purchase requisitions", size=19, bold=True))
        search_row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
        self.search_input = TextInput(
            text=getattr(self, "search_query", ""),
            hint_text="Search requests",
            multiline=False,
        )
        search_row.add_widget(self.search_input)
        search_row.add_widget(
            self._button(
                "Search",
                lambda _button: self._search_requisitions(),
            )
        )
        self.content.add_widget(search_row)
        self._add_button_row(self._button("New requisition", lambda _button: self._new_requisition()))
        self.requisition_rows = BoxLayout(
            orientation="vertical",
            spacing=dp(6),
            size_hint_y=None,
        )
        self.requisition_rows.bind(minimum_height=self.requisition_rows.setter("height"))
        self.content.add_widget(self.requisition_rows)
        self._load_requisitions()
        self._add_button_row(
            self._button("Submit", lambda _button: self._submit_requisition()),
            self._button("Approve", lambda _button: self._decide_requisition("Approved")),
            self._button("Reject", lambda _button: self._decide_requisition("Rejected")),
        )

    def _search_requisitions(self) -> None:
        self.search_query = self.search_input.text
        self._load_requisitions()

    def _load_requisitions(self) -> None:
        if not hasattr(self, "requisition_rows"):
            return
        self.requisition_rows.clear_widgets()
        rows = self.service.requisitions(self.actor_id, self.search_input.text)
        if not rows:
            self.requisition_rows.add_widget(self._label("No requisitions match."))
        for row in rows:
            button = self._button(
                f"{'✓ ' if row['requisition_id'] == self.selected_requisition_id else ''}"
                f"{row['number'] or 'Draft'} · {row['status']} · {row['purpose']}",
                lambda _button, request_id=row["requisition_id"]: self._select_requisition(request_id),
                height=56,
            )
            self.requisition_rows.add_widget(button)

    def _select_requisition(self, requisition_id: int) -> None:
        self.selected_requisition_id = requisition_id
        self._load_requisitions()

    def _new_requisition(self) -> None:
        fields = [
            {"key": "purpose", "label": "Purpose", "required": True},
            {"key": "department", "label": "Department", "required": True},
            {"key": "needed_by", "label": "Needed by (YYYY-MM-DD)", "initial": ""},
            {
                "key": "items",
                "label": "Items, one per line: description | quantity | unit",
                "initial": "Item | 1 | each",
                "multiline": True,
                "required": True,
            },
        ]

        def save(values: dict[str, str]) -> None:
            items = []
            for line in values["items"].splitlines():
                if not line.strip():
                    continue
                parts = [part.strip() for part in line.split("|")]
                if len(parts) != 3:
                    raise ValueError("Each item line must use: description | quantity | unit.")
                items.append({"description": parts[0], "quantity": parts[1], "unit": parts[2]})
            self.service.create_requisition(
                self.actor_id,
                values["purpose"],
                values["department"],
                values["needed_by"] or None,
                items,
            )

        self._form_popup("New requisition", fields, save)

    def _submit_requisition(self) -> None:
        if self.selected_requisition_id is None:
            return self._message("Select a requisition first.")
        self._run_action(
            lambda: self.service.submit_requisition(self.selected_requisition_id, self.actor_id)
        )

    def _decide_requisition(self, decision: str) -> None:
        if self.selected_requisition_id is None:
            return self._message("Select a requisition first.")
        label = "Rejection reason" if decision == "Rejected" else "Approval comment (optional)"
        self._form_popup(
            decision + " requisition",
            [{"key": "comment", "label": label, "required": decision == "Rejected"}],
            lambda values: self.service.decide_requisition(
                self.selected_requisition_id, self.actor_id, decision, values["comment"]
            ),
        )

    def _render_procurement(self) -> None:
        self.content.add_widget(self._label("Suppliers", size=19, bold=True))
        self._add_button_row(self._button("Add supplier", lambda _button: self._add_supplier()))
        for supplier in self.service.suppliers(include_inactive=True):
            self.content.add_widget(
                self._label(
                    f"{supplier['name']} · {'Active' if supplier['active'] else 'Inactive'}"
                    + (f" · {supplier['contact_email']}" if supplier["contact_email"] else "")
                )
            )
            self._add_button_row(
                self._button(
                    "Edit",
                    lambda _button, supplier_id=supplier["supplier_id"]: self._edit_supplier(supplier_id),
                ),
                self._button(
                    "Deactivate",
                    lambda _button, supplier_id=supplier["supplier_id"]: self._deactivate_supplier(supplier_id),
                ),
            )
        self.content.add_widget(self._label("Quotations", size=17, bold=True))
        self._add_button_row(
            self._button("Record quotation", lambda _button: self._add_quotation()),
            self._button("Select supplier", lambda _button: self._select_quotation()),
        )
        for quote in self.service.quotations():
            self.content.add_widget(
                self._label(
                    f"{quote['requisition_number']} · {quote['supplier_name']} · "
                    f"{quote['currency']} {quote['quoted_total']:,.2f} · "
                    f"{'Selected' if quote['selected'] else 'Not selected'}"
                )
            )
        self._add_button_row(self._button("Create purchase order", lambda _button: self._create_po()))

    def _add_supplier(self) -> None:
        fields = [
            {"key": "name", "label": "Supplier name", "required": True},
            {"key": "email", "label": "Contact email"},
            {"key": "phone", "label": "Phone"},
        ]
        self._form_popup(
            "Add supplier",
            fields,
            lambda values: self.service.add_supplier(
                self.actor_id, values["name"], values["email"], values["phone"]
            ),
        )

    def _edit_supplier(self, supplier_id: int) -> None:
        supplier = next(
            (row for row in self.service.suppliers(include_inactive=True) if row["supplier_id"] == supplier_id),
            None,
        )
        if supplier is None:
            return self._message("Supplier not found.")
        fields = [
            {"key": "name", "label": "Supplier name", "initial": supplier["name"], "required": True},
            {"key": "email", "label": "Contact email", "initial": supplier["contact_email"]},
            {"key": "phone", "label": "Phone", "initial": supplier["phone"]},
        ]
        self._form_popup(
            "Edit supplier",
            fields,
            lambda values: self.service.update_supplier(
                self.actor_id, supplier_id, values["name"], values["email"], values["phone"]
            ),
        )

    def _deactivate_supplier(self, supplier_id: int) -> None:
        self._confirm(
            "Deactivate supplier?",
            "The supplier remains in historical records and cannot be used for new quotes.",
            lambda: self.service.deactivate_supplier(self.actor_id, supplier_id),
        )

    def _add_quotation(self) -> None:
        requests = [
            row for row in self.service.requisitions(self.actor_id)
            if row["status"] == "Approved"
        ]
        suppliers = self.service.suppliers()
        if not requests or not suppliers:
            return self._message("An approved requisition and active supplier are required.")
        request_labels = {
            f"{row['number']} · {row['purpose']}": row["requisition_id"] for row in requests
        }
        supplier_labels = {
            f"{row['name']} (#{row['supplier_id']})": row["supplier_id"] for row in suppliers
        }
        fields = [
            {"key": "request", "label": "Requisition", "choices": tuple(request_labels)},
            {"key": "supplier", "label": "Supplier", "choices": tuple(supplier_labels)},
            {"key": "reference", "label": "Quote reference", "required": True},
            {"key": "quote_date", "label": "Quote date (YYYY-MM-DD)", "initial": date.today().isoformat()},
            {"key": "valid_until", "label": "Valid until (optional)"},
            {"key": "currency", "label": "Currency", "initial": "INR"},
            {"key": "total", "label": "Quoted total", "initial": "0"},
        ]

        def save(values: dict[str, str]) -> None:
            self.service.create_quotation(
                self.actor_id,
                request_labels[values["request"]],
                supplier_labels[values["supplier"]],
                values["reference"],
                values["quote_date"],
                values["valid_until"] or None,
                values["currency"],
                values["total"],
            )

        self._form_popup("Record quotation", fields, save)

    def _select_quotation(self) -> None:
        quotes = [row for row in self.service.quotations() if not row["selected"]]
        if not quotes:
            return self._message("No unselected quotations are available.")
        choices = {
            f"{row['requisition_number']} · {row['supplier_name']} · "
            f"{row['currency']} {row['quoted_total']:,.2f}": row["quote_id"]
            for row in quotes
        }
        self._form_popup(
            "Choose quotation",
            [
                {"key": "quote", "label": "Quotation", "choices": tuple(choices)},
                {"key": "rationale", "label": "Selection rationale", "required": True},
            ],
            lambda values: self.service.select_quotation(
                self.actor_id, choices[values["quote"]], values["rationale"]
            ),
        )

    def _create_po(self) -> None:
        requests = [
            row for row in self.service.requisitions(self.actor_id)
            if row["status"] in ("Approved", "Sourcing")
        ]
        if not requests:
            return self._message("No approved requisitions are available.")
        choices = {f"{row['number']} · {row['purpose']}": row["requisition_id"] for row in requests}
        self._form_popup(
            "Create purchase order",
            [{"key": "request", "label": "Requisition", "choices": tuple(choices)}],
            lambda values: self.service.create_purchase_order(
                self.actor_id, choices[values["request"]]
            ),
        )

    def _render_orders(self) -> None:
        self.content.add_widget(self._label("Purchase orders", size=19, bold=True))
        orders = self.service.purchase_orders()
        if not orders:
            self.content.add_widget(self._label("No purchase orders yet."))
        for order in orders:
            self.content.add_widget(
                self._label(
                    f"{order['number']} · {order['status']} · {order['supplier_name']} · "
                    f"{order['currency']} {order['total_amount']:,.2f}"
                )
            )
            self._add_button_row(
                self._button(
                    "Record receipt",
                    lambda _button, po_id=order["po_id"]: self._record_receipt(po_id),
                ),
                self._button(
                    "Export PO",
                    lambda _button, po_id=order["po_id"]: self._export_po(po_id),
                ),
                self._button(
                    "Record invoice",
                    lambda _button, po_id=order["po_id"]: self._record_invoice(po_id),
                ),
            )
        self.content.add_widget(self._label("Invoices (status recordkeeping only)", size=17, bold=True))
        for invoice in self.service.invoices():
            self.content.add_widget(
                self._label(
                    f"{invoice['po_number']} · {invoice['reference']} · "
                    f"{invoice['payment_status']} · {invoice['currency']} {invoice['amount']:,.2f}"
                )
            )

    def _record_receipt(self, po_id: int) -> None:
        items = self.service.po_items(po_id)
        fields = [
            {
                "key": f"quantity_{item['po_item_id']}",
                "label": f"{item['description']} (ordered {item['quantity']} {item['unit']}; 0 to skip)",
                "initial": "0",
            }
            for item in items
        ]
        fields.append({"key": "notes", "label": "Receipt notes"})

        def save(values: dict[str, str]) -> None:
            received = [
                {"po_item_id": item["po_item_id"], "quantity": values[f"quantity_{item['po_item_id']}"]}
                for item in items
                if float(values[f"quantity_{item['po_item_id']}"] or "0") > 0
            ]
            self.service.record_receipt(self.actor_id, po_id, received, values["notes"])

        self._form_popup("Record goods receipt", fields, save)

    def _record_invoice(self, po_id: int) -> None:
        order = next(row for row in self.service.purchase_orders() if row["po_id"] == po_id)
        fields = [
            {"key": "reference", "label": "Invoice reference", "required": True},
            {"key": "invoice_date", "label": "Invoice date (YYYY-MM-DD)", "initial": date.today().isoformat()},
            {"key": "amount", "label": f"Amount ({order['currency']})", "initial": "0"},
            {"key": "due_date", "label": "Due date (optional)"},
            {"key": "status", "label": "Payment status", "choices": INVOICE_STATUSES},
        ]
        self._form_popup(
            "Record invoice",
            fields,
            lambda values: self.service.record_invoice(
                self.actor_id,
                po_id,
                values["reference"],
                values["invoice_date"],
                values["amount"],
                values["due_date"] or None,
                values["status"],
            ),
        )

    def _export_po(self, po_id: int) -> None:
        order = next(row for row in self.service.purchase_orders() if row["po_id"] == po_id)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        destination = self.export_dir / f"{order['number']}.html"
        if not self._run_action(
            lambda: self.service.export_purchase_order_html(po_id, destination)
        ):
            return
        self._message(f"Purchase order saved to:\n{destination}")

    def _render_reports(self) -> None:
        self.content.add_widget(self._label("Reports and local backup", size=19, bold=True))
        self.content.add_widget(
            self._label(
                "Exports are saved in this app's private storage. "
                "This device has a separate database; it does not sync with desktop."
            )
        )
        self._add_button_row(
            self._button("Export requisitions CSV", lambda _button: self._export_csv()),
            self._button("Create database backup", lambda _button: self._backup()),
        )
        self.content.add_widget(self._label("Recent audit history", size=17, bold=True))
        for event in self.service.audit_events(80):
            self.content.add_widget(
                self._label(
                    f"{event['occurred_at'][:16].replace('T', ' ')} · "
                    f"{event['actor_name'] or 'System'} · {event['action']} · "
                    f"{event['entity_type']} #{event['entity_id']} · {event['summary']}"
                )
            )

    def _export_csv(self) -> None:
        self.export_dir.mkdir(parents=True, exist_ok=True)
        destination = self.export_dir / "requisitions.csv"
        if not self._run_action(
            lambda: self.service.export_requisitions_csv(self.actor_id, destination)
        ):
            return
        self._message(f"CSV saved to:\n{destination}")

    def _backup(self) -> None:
        self.export_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = self.export_dir / f"procurement-backup-{stamp}.sqlite3"
        if not self._run_action(lambda: self.service.backup_to(self.actor_id, destination)):
            return
        self._message(f"Backup saved to:\n{destination}")

    def _run_action(self, action) -> bool:
        try:
            action()
        except (ValueError, OSError, sqlite3.Error) as error:
            self._message(f"Could not complete action:\n{error}")
            return False
        self.render_section()
        return True

    def _form_popup(self, title: str, fields: list[dict], on_save) -> None:
        body = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(12), size_hint_y=None)
        body.bind(minimum_height=body.setter("height"))
        inputs: dict[str, object] = {}
        for field in fields:
            body.add_widget(self._label(field["label"], size=14))
            if "choices" in field:
                options = tuple(str(value) for value in field["choices"])
                widget = Spinner(
                    text=options[0] if options else "",
                    values=options,
                    size_hint_y=None,
                    height=dp(48),
                )
            else:
                widget = TextInput(
                    text=str(field.get("initial", "")),
                    hint_text=field["label"],
                    multiline=bool(field.get("multiline")),
                    size_hint_y=None,
                    height=dp(100) if field.get("multiline") else dp(48),
                )
            inputs[field["key"]] = widget
            body.add_widget(widget)

        actions = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        save_button = Button(text="Save")
        cancel_button = Button(text="Cancel")
        actions.add_widget(cancel_button)
        actions.add_widget(save_button)
        body.add_widget(actions)
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(body)
        popup = Popup(title=title, content=scroll, size_hint=(0.94, 0.88), auto_dismiss=False)

        def save(_button) -> None:
            values = {key: widget.text.strip() for key, widget in inputs.items()}
            for field in fields:
                if field.get("required") and not values[field["key"]]:
                    return self._message(f"{field['label']} is required.")
            try:
                on_save(values)
            except (ValueError, OSError, sqlite3.Error) as error:
                return self._message(f"Could not complete action:\n{error}")
            popup.dismiss()
            self.render_section()
            self._message("Saved.")

        save_button.bind(on_release=save)
        cancel_button.bind(on_release=lambda _button: popup.dismiss())
        popup.open()

    def _confirm(self, title: str, message: str, action) -> None:
        content = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(12))
        content.add_widget(self._label(message))
        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        popup = Popup(title=title, content=content, size_hint=(0.9, 0.35))
        buttons.add_widget(self._button("Cancel", lambda _button: popup.dismiss()))
        buttons.add_widget(
            self._button(
                "Continue",
                lambda _button: (popup.dismiss(), self._run_action(action)),
            )
        )
        content.add_widget(buttons)
        popup.open()

    def _message(self, message: str) -> None:
        content = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(12))
        content.add_widget(self._label(message))
        popup = Popup(title="PMS", content=content, size_hint=(0.9, 0.42))
        content.add_widget(self._button("OK", lambda _button: popup.dismiss()))
        popup.open()
