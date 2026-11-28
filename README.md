# Procurement Management System (PMS)

An offline-first Windows desktop prototype for a small organization or college. The UI is built with Python Tkinter and the local persistence/business-rule layer uses SQLite.

## Run from source

1. Install Python 3.10 or later with Tcl/Tk enabled.
2. From this folder, run `python run.py`.
3. Use the role selector to demonstrate requester, approver, procurement, receiving, and administrator actions. Login/registration are intentionally omitted from the prototype demonstration.

The database is created in the current user's application-data directory:

- Windows: `%LOCALAPPDATA%\\ProcurementManagementSystem\\procurement.sqlite3`
- Linux: `$XDG_DATA_HOME/ProcurementManagementSystem/procurement.sqlite3`, or `~/.local/share/ProcurementManagementSystem/procurement.sqlite3`

The application seeds non-password demo identities for each role on first run. Do not use the prototype for real purchasing or confidential data.

## Prototype workflows

- Draft, submit, approve, or reject requisitions, with item validation and an approval history.
- Maintain and deactivate suppliers.
- Record quotations against approved requisitions, choose a supplier with a rationale, and create a numbered PO record.
- Record partial/full receipts and prevent cumulative quantities from exceeding ordered quantities.
- Record invoice details and payment status (recordkeeping only; no money movement).
- Search requisitions; review dashboards and append-only audit events.
- Export the requisition register to CSV and create a SQLite backup.

Google Form and Excel imports are not implemented until representative source files, mappings, and duplicate-handling rules are supplied. There is no live Google API, payment integration, or multi-user/cloud database.

## Tests

From the project folder:

```text
python -m unittest discover -s tests -v
```

## Build the Windows executable

The source can be run on supported desktop Python installations. A native Windows `.exe` is built on a Windows runner by the GitHub Actions workflow in `.github/workflows/build-windows.yml`; Linux cannot produce the same native Windows executable locally. After the workflow succeeds, download the `PMS-Windows-exe` artifact from the Actions run.

Academic submission documents and source templates are kept outside this source repository. They are not required to run the prototype.
