"""Deterministic data engine tools (explore, quality check, clean, chart, export, undo)."""

from __future__ import annotations

import csv
import math
import shutil
from datetime import datetime, timezone
from html import escape
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pandas as pd
import pymupdf


def get_csv_delimiter(path: Path, encoding: str = "utf-8-sig") -> str:
    # Prefer the default comma when both separators produce consistent columns.
    with path.open(encoding=encoding, newline="") as stream:
        for delimiter in (",", ";"):
            stream.seek(0)
            try:
                sample = islice(csv.reader(stream, delimiter=delimiter, strict=True), 20)
                widths = {len(row) for row in sample if row and (len(row) > 1 or row[0].strip())}
            except csv.Error:
                continue
            if len(widths) == 1 and next(iter(widths)) > 1:
                return delimiter
    return ","


def get_csv_options(path: Path) -> dict[str, str]:
    with path.open("rb") as stream:
        bom = stream.read(2)
    encodings = ("utf-16",) if bom in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1256", "latin1")
    for encoding in encodings:
        try:
            with path.open(encoding=encoding) as stream:
                while stream.read(65_536):
                    pass
        except UnicodeDecodeError:
            continue
        return {"sep": get_csv_delimiter(path, encoding), "encoding": encoding}
    raise ValueError("Invalid CSV encoding")


def load_df(path: str | Path) -> pd.DataFrame:
    p = Path(path)
    if p.suffix.lower() == ".csv":
        return pd.read_csv(p, **get_csv_options(p))
    return pd.read_excel(p)


def save_df(df: pd.DataFrame, path: str | Path) -> None:
    p = Path(path)
    if p.suffix.lower() == ".csv":
        df.to_csv(p, index=False)
    else:
        df.to_excel(p, index=False)


def explore_data(dataset_path: str) -> dict[str, Any]:
    df = load_df(dataset_path)
    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    summary_stats = {}
    for col in numeric_cols[:10]:
        s = df[col].replace([math.inf, -math.inf], math.nan).dropna()
        if not s.empty:
            summary_stats[col] = {
                "count": int(s.count()),
                "mean": round(float(s.mean()), 4),
                "min": round(float(s.min()), 4),
                "max": round(float(s.max()), 4),
            }
    return {
        "success": True,
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "column_names": df.columns.tolist(),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
        "preview": [
            {key: value if pd.notna(value) and value not in (math.inf, -math.inf) else None for key, value in row.items()}
            for row in df.head(5).to_dict(orient="records")
        ],
        "numeric_summary": summary_stats,
    }


def check_quality(dataset_path: str) -> dict[str, Any]:
    df = load_df(dataset_path)
    missing = {c: int(df[c].isna().sum()) for c in df.columns if df[c].isna().sum() > 0}
    duplicates = int(df.duplicated().sum())
    return {
        "success": True,
        "total_rows": int(len(df)),
        "duplicate_rows": duplicates,
        "missing_by_column": missing,
        "total_missing_cells": int(sum(missing.values())),
    }


def summarize_numeric(dataset_path: str, requested_column: str, operation: str) -> dict[str, Any]:
    df = load_df(dataset_path)
    columns = df.select_dtypes(include="number").columns.tolist()
    requested = requested_column.strip(' «»"\'').casefold()
    named = [col for col in columns if col.strip().casefold() == requested]
    if len(named) != 1:
        return {"success": False, "error": "حدّد اسم عمود رقمي واحد كما يظهر في المعاينة. هذه الأداة تحسب العمود كاملًا."}

    column = named[0]
    values = df[column].replace([math.inf, -math.inf], math.nan).dropna()
    if values.empty:
        return {"success": False, "error": "العمود المحدد لا يحتوي على قيم رقمية قابلة للحساب."}
    aggregates = {"sum": values.sum, "mean": values.mean, "min": values.min, "max": values.max}
    value = aggregates[operation]()
    if hasattr(value, "item"):
        value = value.item()
    if not math.isfinite(value):
        return {"success": False, "error": "تعذّر حساب قيمة منتهية لهذا العمود."}
    return {"success": True, "operation": operation, "column": column, "count": len(values), "value": value}


def clean_data(
    dataset_path: str,
    snapshot_dir: Path,
    drop_duplicates: bool = True,
    fill_numeric_median: bool = True,
    drop_empty_rows: bool = True,
    output_path: Path | None = None,
) -> dict[str, Any]:
    src = Path(dataset_path)
    original = load_df(src)
    df = original.copy()
    before_rows = len(df)
    before_missing = int(df.isna().sum().sum())

    if drop_empty_rows:
        df = df.dropna(how="all")
    if drop_duplicates:
        df = df.drop_duplicates()
    if fill_numeric_median:
        for col in df.select_dtypes(include="number").columns:
            if df[col].isna().any():
                df[col] = df[col].fillna(df[col].median())

    after_rows = len(df)
    after_missing = int(df.isna().sum().sum())
    changed = not df.equals(original)
    snapshot_path = None
    if changed and output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        save_df(df, output_path)
        snapshot_path = src
    elif changed:
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        snapshot_path = snapshot_dir / f"{src.stem}_snap_{ts}{src.suffix}"
        with TemporaryDirectory(dir=src.parent) as stage:
            staged = Path(stage) / src.name
            save_df(df, staged)
            shutil.copy2(src, snapshot_path)
            staged.replace(src)

    diff_summary = (
        f"الصفوف قبل التنظيف {before_rows} وبعده {after_rows}\n"
        f"الخلايا المفقودة قبل التنظيف {before_missing} وبعده {after_missing}"
    )
    return {
        "success": True,
        "tool": "clean_data",
        "diff_summary": diff_summary,
        "changed": changed,
        "snapshot_path": str(snapshot_path) if snapshot_path else None,
        "rows_after": after_rows,
        "missing_after": after_missing,
    }


def generate_chart_spec(
    dataset_path: str,
    chart_type: str = "auto",
    x_col: str | None = None,
    y_col: str | None = None,
) -> dict[str, Any]:
    df = load_df(dataset_path)
    num_cols = df.select_dtypes(include="number").columns.tolist()
    cat_cols = df.select_dtypes(exclude="number").columns.tolist()

    chosen_x = x_col or (cat_cols[0] if cat_cols else (df.columns[0] if len(df.columns) else None))
    chosen_y = y_col or (num_cols[0] if num_cols else None)

    if chosen_y not in num_cols:
        return {"success": False, "error": "يحتاج الرسم إلى عمود يحتوي على أرقام."}

    series = df[chosen_y].replace([math.inf, -math.inf], math.nan).dropna()
    if chosen_x in df.columns and chosen_x != chosen_y:
        series = series.groupby(df.loc[series.index, chosen_x], sort=False, dropna=False).sum().head(15)
        labels = ["قيمة مفقودة" if pd.isna(key) else str(key) for key in series.index]
    else:
        chosen_x = None
        series = series.head(20)
        labels = [str(index + 1) for index in series.index]

    if series.empty or not all(math.isfinite(value) for value in series):
        return {"success": False, "error": "لا توجد قيم رقمية منتهية تصلح للرسم."}

    return {
        "success": True,
        "chart_type": "bar" if chart_type == "auto" else chart_type,
        "x_column": chosen_x,
        "y_column": chosen_y,
        "labels": labels,
        "values": [float(value) for value in series],
    }


def export_report(dataset_path: str, export_dir: Path, session_id: str, fmt: str) -> Path:
    df = load_df(dataset_path)
    export_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt.lower()
    brand_dir = Path(__file__).resolve().parents[2] / "assets" / "brand"
    frame_path = brand_dir / "frame.png"
    wordmark_path = brand_dir / "wordmark.png"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if fmt == "csv":
        out = export_dir / f"{session_id}_asaas_data.csv"
        df.to_csv(out, index=False, encoding="utf-8-sig")
        return out

    if fmt in {"xlsx", "excel"}:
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

    if fmt == "pdf":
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

    raise ValueError(f"Unsupported export format: {fmt}")
