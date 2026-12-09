"""Branded report exporter for ASAAS Data Detective (CSV, Excel, PDF)."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from pathlib import Path

import pandas as pd
import pymupdf

from modules.tools.data_engine import check_quality, explore_data, load_df


def _brand_assets() -> tuple[Path, Path]:
    brand_dir = Path(__file__).resolve().parents[2] / "assets" / "brand"
    return brand_dir / "frame.png", brand_dir / "wordmark.png"


def _export_csv(df: pd.DataFrame, export_dir: Path, session_id: str) -> Path:
    out = export_dir / f"{session_id}_asaas_data.csv"
    df.to_csv(out, index=False, encoding="utf-8")
    return out


def _export_excel(
    df: pd.DataFrame,
    dataset_path: str,
    export_dir: Path,
    session_id: str,
    timestamp: str,
    wordmark_path: Path,
) -> Path:
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    out = export_dir / f"{session_id}_asaas_report.xlsx"
    summary = explore_data(dataset_path)
    quality = check_quality(dataset_path)

    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="البيانات", index=False, startrow=4)
        wb = writer.book
        ws = writer.sheets["البيانات"]
        ws.views.sheetView[0].rightToLeft = True

        ink_fill = PatternFill("solid", fgColor="221F1F")
        gold_fill = PatternFill("solid", fgColor="BA9555")
        sand_fill = PatternFill("solid", fgColor="ECE5D7")
        zebra_fill = PatternFill("solid", fgColor="FCF9F5")
        thin_side = Side(style="thin", color="D3C6B4")
        border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        max_col = max(len(df.columns), 4)
        last_col_letter = get_column_letter(max_col)

        ws.merge_cells(f"A1:{last_col_letter}2")
        ws["A1"] = "شركة أساس للذكاء الاصطناعي — تقرير محقق البيانات (Data Detective)"
        ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="F6F0E5")
        ws["A1"].fill = ink_fill
        ws["A1"].alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[1].height = 24
        ws.row_dimensions[2].height = 24

        ws.merge_cells(f"A3:{last_col_letter}3")
        ws["A3"] = (
            f"الجلسة: {session_id}  |  التاريخ: {timestamp}  |  "
            f"الصفوف: {summary['rows']}  |  الأعمدة: {summary['columns']}  |  "
            f"المكرر: {quality['duplicate_rows']}  |  المفقود: {quality['total_missing_cells']}"
        )
        ws["A3"].font = Font(name="Calibri", size=10, bold=True, color="221F1F")
        ws["A3"].fill = sand_fill
        ws["A3"].alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[3].height = 22
        ws.row_dimensions[4].height = 8

        if wordmark_path.is_file():
            logo = XLImage(str(wordmark_path))
            logo.height = 38
            logo.width = 94
            ws.add_image(logo, f"{last_col_letter}1")

        header_row = 5
        ws.row_dimensions[header_row].height = 24
        for col_idx in range(1, len(df.columns) + 1):
            cell = ws.cell(row=header_row, column=col_idx)
            cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            cell.fill = gold_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border

        for row_idx in range(header_row + 1, header_row + 1 + len(df)):
            ws.row_dimensions[row_idx].height = 20
            for col_idx in range(1, len(df.columns) + 1):
                cell = ws.cell(row=row_idx, column=col_idx)
                cell.font = Font(name="Calibri", size=10, color="221F1F")
                if row_idx % 2 == 0:
                    cell.fill = zebra_fill
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.border = border

        for col_idx, col_name in enumerate(df.columns, start=1):
            col_values = [str(col_name)] + [str(v) for v in df.iloc[:50, col_idx - 1].tolist()]
            width = min(max(len(v) for v in col_values) + 6, 36)
            ws.column_dimensions[get_column_letter(col_idx)].width = max(width, 14)

        q_ws = wb.create_sheet("ملخص الجودة")
        q_ws.views.sheetView[0].rightToLeft = True
        q_rows = [
            ("المؤشر", "القيمة"),
            ("الشركة", "شركة أساس الذكاء الاصطناعي (ai-asaas.com)"),
            ("رقم الجلسة", session_id),
            ("تاريخ التصدير", timestamp),
            ("إجمالي الصفوف", summary["rows"]),
            ("عدد الأعمدة", summary["columns"]),
            ("الصفوف المكررة", quality["duplicate_rows"]),
            ("الخلايا المفقودة", quality["total_missing_cells"]),
        ]
        for r_i, (k, v) in enumerate(q_rows, start=1):
            c1, c2 = q_ws.cell(row=r_i, column=1, value=k), q_ws.cell(row=r_i, column=2, value=v)
            is_hdr = r_i == 1
            c1.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF" if is_hdr else "221F1F")
            c2.font = Font(name="Calibri", size=11, bold=is_hdr, color="FFFFFF" if is_hdr else "221F1F")
            if is_hdr:
                c1.fill = gold_fill
                c2.fill = gold_fill
            elif r_i % 2 == 0:
                c1.fill = zebra_fill
                c2.fill = zebra_fill
            c1.border = border
            c2.border = border
            c1.alignment = Alignment(horizontal="right", vertical="center")
            c2.alignment = Alignment(horizontal="right", vertical="center")
        q_ws.column_dimensions["A"].width = 26
        q_ws.column_dimensions["B"].width = 42

    return out


def _export_pdf(
    df: pd.DataFrame,
    dataset_path: str,
    export_dir: Path,
    session_id: str,
    timestamp: str,
    frame_path: Path,
    wordmark_path: Path,
) -> Path:
    out = export_dir / f"{session_id}_asaas_report.pdf"
    summary = explore_data(dataset_path)
    quality = check_quality(dataset_path)
    cols_html = "، ".join(escape(str(column)) for column in summary["column_names"][:15])

    preview_cols = list(df.columns[:6])
    thead = "".join(f"<th>{escape(str(c))}</th>" for c in preview_cols)
    trows = ""
    for _, row in df.head(10).iterrows():
        cells = "".join(
            f"<td>{escape('' if pd.isna(row[c]) else str(row[c])[:28])}</td>"
            for c in preview_cols
        )
        trows += f"<tr>{cells}</tr>"

    body = f"""
    <div dir="rtl" class="doc">
      <table class="hdr-tbl">
        <tr>
          <td class="hdr-right">
            <h1>تقرير محقق البيانات الرسمي</h1>
            <p class="sub">شركة أساس الذكاء الاصطناعي · لذكاء أكثر سيادة</p>
          </td>
          <td class="hdr-left">
            <div>الجلسة: <bdi dir="ltr">{escape(session_id)}</bdi></div>
            <div>التاريخ: <bdi dir="ltr">{escape(timestamp)}</bdi></div>
          </td>
        </tr>
      </table>

      <table class="kpi-tbl">
        <tr>
          <td class="kpi"><div class="k-lbl">إجمالي الصفوف</div><div class="k-val">{summary['rows']}</div></td>
          <td class="kpi"><div class="k-lbl">الأعمدة</div><div class="k-val">{summary['columns']}</div></td>
          <td class="kpi"><div class="k-lbl">الصفوف المكررة</div><div class="k-val">{quality['duplicate_rows']}</div></td>
          <td class="kpi"><div class="k-lbl">الخلايا المفقودة</div><div class="k-val">{quality['total_missing_cells']}</div></td>
        </tr>
      </table>

      <p class="cols"><strong>الأعمدة:</strong> {cols_html}</p>
      <table class="data-tbl">
        <thead><tr>{thead}</tr></thead>
        <tbody>{trows}</tbody>
      </table>
    </div>
    """
    css = """
    .doc { font-family: sans-serif; color: #221f1f; text-align: right; font-size: 9pt; }
    .hdr-tbl { width: 100%; border-collapse: collapse; border-bottom: 2px solid #ba9555; margin-bottom: 12px; }
    .hdr-tbl td { border: none; padding: 0 0 8px 0; vertical-align: bottom; }
    .hdr-right { text-align: right; }
    .hdr-left { text-align: left; font-size: 8pt; color: #555; }
    h1 { font-size: 16pt; color: #221f1f; margin: 0 0 3px 0; }
    .sub { font-size: 9pt; color: #8f6626; margin: 0; }
    .kpi-tbl { width: 100%; border-collapse: separate; border-spacing: 6px; margin-bottom: 10px; }
    .kpi { width: 25%; background: #fcf9f5; border: 1px solid #d3c6b4; padding: 7px 6px; text-align: center; }
    .k-lbl { font-size: 8pt; color: #666; margin-bottom: 2px; }
    .k-val { font-size: 13pt; font-weight: bold; color: #8f6626; }
    .cols { font-size: 8.5pt; background: #f5efe4; padding: 6px 8px; margin-bottom: 10px; border-right: 3px solid #ba9555; }
    .data-tbl { width: 100%; border-collapse: collapse; font-size: 8pt; }
    .data-tbl th { background: #ba9555; color: #ffffff; padding: 5px 6px; border: 1px solid #a07c3f; text-align: right; }
    .data-tbl td { padding: 4px 6px; border: 1px solid #d3c6b4; text-align: right; }
    .data-tbl tr:nth-child(even) td { background: #fcf9f5; }
    """
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        if frame_path.is_file():
            page.insert_image(page.rect, filename=str(frame_path))
        if wordmark_path.is_file():
            page.insert_image(pymupdf.Rect(48, 30, 178, 82), filename=str(wordmark_path), keep_proportion=True)
        page.insert_htmlbox(pymupdf.Rect(48, 92, 547, 768), body, css=css)
        doc.save(out, garbage=4, deflate=True)
    return out


def export_report(dataset_path: str, export_dir: Path, session_id: str, fmt: str) -> Path:
    """Export the session dataset as ASAAS-branded CSV, Excel, or PDF."""
    df = load_df(dataset_path)
    export_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt.lower()
    frame_path, wordmark_path = _brand_assets()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if fmt == "csv":
        return _export_csv(df, export_dir, session_id)
    if fmt in {"xlsx", "excel"}:
        return _export_excel(df, dataset_path, export_dir, session_id, timestamp, wordmark_path)
    if fmt == "pdf":
        return _export_pdf(df, dataset_path, export_dir, session_id, timestamp, frame_path, wordmark_path)
    raise ValueError(f"Unsupported export format: {fmt}")
