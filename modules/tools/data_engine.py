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


from modules.tools.report_exporter import export_report  # noqa: E402,F401
