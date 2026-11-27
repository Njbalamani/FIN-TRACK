"""Real financial report generation in PDF, Excel and CSV."""
import csv
import os
import uuid

from django.conf import settings
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import ExpenseRecord, IncomeRecord
from .services import category_breakdown, expense_total, income_total, money


def _rows(user, start, end, category_id=None):
    expenses = ExpenseRecord.objects.filter(user=user, date__range=(start, end)).select_related("category").order_by("date")
    incomes = IncomeRecord.objects.filter(user=user, date__range=(start, end)).order_by("date")
    if category_id:
        expenses = expenses.filter(category_id=category_id)
    return list(incomes), list(expenses)


def _summary(user, start, end, category_id=None):
    income = income_total(user, start, end)
    expenses = expense_total(user, start, end, category_id)
    return {
        "Period": f"{start.isoformat()} to {end.isoformat()}",
        "Total income": str(money(income)),
        "Total expenses": str(money(expenses)),
        "Net": str(money(income - expenses)),
        "Transaction count": str(len(_rows(user, start, end, category_id)[0]) + len(_rows(user, start, end, category_id)[1])),
    }


def _file_path(user, extension):
    directory = os.path.join(settings.MEDIA_ROOT, "reports", f"user_{user.pk}")
    os.makedirs(directory, exist_ok=True)
    return os.path.join(directory, f"report_{uuid.uuid4().hex}.{extension}")


def _csv_report(user, start, end, category_id, path):
    incomes, expenses = _rows(user, start, end, category_id)
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Date", "Type", "Category", "Description", "Amount"])
        for row in incomes:
            writer.writerow([row.date.isoformat(), "income", row.category, row.source, str(row.amount)])
        for row in expenses:
            writer.writerow([row.date.isoformat(), "expense", row.category.name, row.merchant or row.description, str(row.amount)])
    return path


def _xlsx_report(user, start, end, category_id, path):
    incomes, expenses = _rows(user, start, end, category_id)
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    header_fill = PatternFill("solid", fgColor="11233A")
    for row_index, (label, value) in enumerate(_summary(user, start, end, category_id).items(), start=1):
        summary.cell(row=row_index, column=1, value=label).font = Font(bold=True, color="D4AF37")
        summary.cell(row=row_index, column=2, value=value)

    for title, records, category_label in (("Income", incomes, "source"), ("Expenses", expenses, "category")):
        sheet = workbook.create_sheet(title)
        headers = ["Date", category_label, "Merchant/Source", "Description", "Amount"]
        sheet.append(headers)
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = Font(bold=True, color="FFFFFF")
        for record in records:
            category = getattr(record, category_label)
            category_name = getattr(category, "name", category)
            sheet.append([
                record.date.isoformat(),
                category_name,
                getattr(record, "merchant", "") or getattr(record, "source", ""),
                record.description,
                float(record.amount),
            ])
        sheet.column_dimensions["D"].width = 40

    category_sheet = workbook.create_sheet("Categories")
    category_sheet.append(["Category", "Amount", "Share (%)"])
    for cell in category_sheet[1]:
        cell.fill = header_fill
        cell.font = Font(bold=True, color="FFFFFF")
    for row in category_breakdown(user, start, end):
        category_sheet.append([row["category"], float(row["amount"]), row["percentage"]])
    workbook.save(path)
    return path


def _pdf_report(user, start, end, category_id, path):
    incomes, expenses = _rows(user, start, end, category_id)
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(path, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm)
    story = [Paragraph("<b>FinTrack Pro Financial Report</b>", styles["Title"]), Spacer(1, 12)]
    summary_data = [["Metric", "Value"]] + [[key, value] for key, value in _summary(user, start, end, category_id).items()]
    table = Table(summary_data, colWidths=[8 * cm, 8 * cm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#11233A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#D4AF37")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6F8")]),
    ]))
    story += [table, Spacer(1, 14), Paragraph("<b>Category breakdown</b>", styles["Heading2"])]
    category_data = [["Category", "Amount", "Share %"]]
    category_data += [[row["category"], str(row["amount"]), str(row["percentage"])] for row in category_breakdown(user, start, end)]
    category_table = Table(category_data, colWidths=[8 * cm, 4 * cm, 4 * cm])
    category_table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9E2EC"))]))
    story += [category_table, Spacer(1, 14), Paragraph(f"<b>Transactions</b> ({len(incomes) + len(expenses)} records)", styles["Heading2"])]
    transaction_data = [["Date", "Type", "Category", "Detail", "Amount"]]
    for row in incomes:
        transaction_data.append([row.date.isoformat(), "Income", row.category, row.source[:40], str(row.amount)])
    for row in expenses:
        transaction_data.append([row.date.isoformat(), "Expense", row.category.name, (row.merchant or row.description)[:40], str(row.amount)])
    transaction_table = Table(transaction_data, colWidths=[2.5 * cm, 2 * cm, 3.5 * cm, 5.5 * cm, 3 * cm], repeatRows=1)
    transaction_table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story.append(transaction_table)
    document.build(story)
    return path


def generate_report(user, report_type, file_format, start, end, category_id=None):
    extension = "xlsx" if file_format == "xlsx" else file_format
    path = _file_path(user, extension)
    if file_format == "csv":
        return _csv_report(user, start, end, category_id, path)
    if file_format == "xlsx":
        return _xlsx_report(user, start, end, category_id, path)
    if file_format == "pdf":
        return _pdf_report(user, start, end, category_id, path)
    raise ValueError("Unsupported report format")
