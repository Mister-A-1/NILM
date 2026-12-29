"""Stage 9: concise Excel report (Input Summary + Appliance Events)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

SUMMARY_SHEET = "Input Summary"
EVENTS_SHEET = "Appliance Events"
EVENT_COLUMNS = ["Appliance ID", "Timestamp (s)", "Event", "ΔP (W)", "ΔQ (var)", "ΔIrms (A)", "Status"]


def write_report(output_path: str | Path, summary_rows: list[tuple[str, object, str]], events: pd.DataFrame | None = None) -> Path:
    """Write the workbook. summary_rows are (field, value, unit); events uses EVENT_COLUMNS."""
    path = Path(output_path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError(f"output_path must end in .xlsx, got {path.name!r}")
    if events is None:
        events = pd.DataFrame(columns=EVENT_COLUMNS)
    path.parent.mkdir(parents=True, exist_ok=True)
    summary = pd.DataFrame(summary_rows, columns=["Field", "Value", "Unit"])
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name=SUMMARY_SHEET, index=False)
        events.to_excel(writer, sheet_name=EVENTS_SHEET, index=False)
        for sheet, widths in ((SUMMARY_SHEET, (36, 44, 10)), (EVENTS_SHEET, (14,) * (len(EVENT_COLUMNS) - 1) + (60,))):
            ws = writer.sheets[sheet]
            for col, width in zip("ABCDEFG", widths):
                ws.column_dimensions[col].width = width
    return path
