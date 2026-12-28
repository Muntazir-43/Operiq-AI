"""Reproducible binary assets for the fictional Operiq AI policy corpus."""

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pymupdf
from docx import Document as DocxDocument

from app.core.config import REPO_ROOT

SAMPLE_DOCS_DIR = REPO_ROOT / "data" / "sample_docs"
DEMO_LABEL = "Operiq AI | Fictional demo policy | Revision 3.0"


def _leave_pdf() -> bytes:
    pages = (
        (
            "Annual leave",
            (
                "Full-time employees receive 20 paid annual leave days per calendar year. Leave "
                "accrues monthly at 1.67 days, subject to the annual cap. Part-time accrual is "
                "prorated by contracted hours. Check the available balance in the HR portal.",
                "For 5 or more consecutive working days of annual leave, submit the request "
                "at least 10 business days before the start date. For shorter requests, submit "
                "at least 3 business days in advance. Your direct manager confirms coverage "
                "and approves the request in the HR portal.",
                "Up to 5 unused annual leave days carry over through Q1 of the following year. "
                "Unused carried-over days expire after March 31. The portal uses the older "
                "balance first. Public holidays do not count as annual leave days.",
            ),
        ),
        (
            "Casual leave and sick leave",
            (
                "Employees receive 8 paid casual leave days per calendar year for personal "
                "errands or short-notice absences. Casual leave may be taken for up to 2 "
                "consecutive working days and does not carry over. Notify your manager before "
                "your shift if practical, and record the absence in the HR portal.",
                "Employees receive 10 paid sick leave days annually. Notify your direct "
                "manager as soon as possible. An illness lasting more than 3 consecutive "
                "working days requires a medical certificate uploaded to HR within 48 hours "
                "of returning to work. Do not send medical information in team chat.",
            ),
        ),
        (
            "Approvals and changes",
            (
                "The direct manager approves routine requests after checking coverage. If they "
                "are unavailable, use the designated delegate shown in the HR portal. Wait for "
                "the approval notification before booking non-refundable travel.",
                "To change or cancel approved leave, update the existing portal request and "
                "notify your manager and handoff owner. The balance is restored when the "
                "cancellation is approved. For an emergency, notify the manager as soon as "
                "practical and ask HR to help record the absence.",
            ),
        ),
    )
    with pymupdf.open() as pdf:
        pdf.set_metadata(
            {
                "title": "Operiq AI Annual and Casual Leave Policy",
                "author": "Operiq AI (Fictional Demo)",
            }
        )
        for number, (heading, paragraphs) in enumerate(pages, start=1):
            page = pdf.new_page()
            page.insert_text((54, 54), DEMO_LABEL, fontsize=10, color=(0.31, 0.27, 0.90))
            page.insert_text((54, 91), heading, fontsize=21)
            remaining = page.insert_textbox(
                pymupdf.Rect(54, 120, 541, 735), "\n\n".join(paragraphs), fontsize=12
            )
            if remaining < 0:
                raise ValueError("Synthetic leave policy text does not fit on the page")
            page.insert_text((54, 785), f"Fictional demo material | Page {number}", fontsize=9)
        return bytes(pdf.tobytes(no_new_id=True, deflate=True))


def _expenses_docx() -> bytes:
    doc = DocxDocument()
    doc.core_properties.title = "Operiq AI Expense Reimbursement Policy"
    doc.core_properties.author = "Operiq AI (Fictional Demo)"
    doc.add_heading("Operiq AI Expense Reimbursement Policy", level=1)
    doc.add_paragraph(DEMO_LABEL)
    doc.add_heading("Eligible expenses", level=2)
    doc.add_paragraph(
        "Claim pre-approved business travel, client meals, and approved equipment only. "
        "Record the business purpose and cost center. Exclude personal upgrades, fines, "
        "companion costs and any expense already paid on a corporate card."
    )
    doc.add_heading("Submission and payment", level=2)
    doc.add_paragraph(
        "Submit itemized receipts through the Finance Expense Form within 15 business days "
        "of the transaction. Enter the original amount and currency and attach proof of "
        "payment when available. Claims after 30 calendar days require VP Finance exception "
        "sign-off. Approved reimbursements are paid in the next monthly payroll cycle."
    )
    doc.add_heading("Exceptions and missing receipts", level=2)
    doc.add_paragraph(
        "Ask Finance for a written exception before incurring an expense above the limit. "
        "When a receipt cannot be recovered, attach a missing-receipt declaration and "
        "payment evidence and ask your direct manager to approve. Finance can return "
        "incomplete claims for correction. Resubmit corrections on the original claim."
    )
    doc.add_heading("Reimbursement limits", level=2)
    table = doc.add_table(rows=0, cols=3)
    table.style = "Light Shading Accent 1"
    for values in (
        ("Category", "Maximum limit (USD)", "Approval required"),
        ("Business Meals", "$65 per day", "Direct manager"),
        ("Domestic Hotel Lodging", "$220 per night", "Direct manager"),
        ("Home Office Ergonomics", "$500 one-time", "Manager + IT/HR"),
        ("Personal Car for Business", "$0.60 per mile", "Direct manager + mileage log"),
    ):
        for cell, value in zip(table.add_row().cells, values, strict=True):
            cell.text = value

    source, result = BytesIO(), BytesIO()
    doc.save(source)
    # DOCX is a ZIP container. Fixed member timestamps keep content hashes reproducible.
    with ZipFile(source) as original, ZipFile(result, "w", compression=ZIP_DEFLATED) as stable:
        for name in original.namelist():
            info = ZipInfo(name)
            info.compress_type = ZIP_DEFLATED
            stable.writestr(info, original.read(name))
    return result.getvalue()


def ensure_binary_sample_docs(sample_dir: Path = SAMPLE_DOCS_DIR) -> None:
    """Generate missing binary fixtures without replacing any existing file."""
    sample_dir.mkdir(parents=True, exist_ok=True)
    for filename, render in (
        ("02_leave_policy.pdf", _leave_pdf),
        ("03_reimbursement_policy.docx", _expenses_docx),
    ):
        path = sample_dir / filename
        if not path.exists():
            payload = render()
            with path.open("xb") as output:
                output.write(payload)
