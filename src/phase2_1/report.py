"""One-sheet Excel workbook of the grouped events, saved as the next test_NNNN.xlsx."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .grouping import UNASSIGNED, appliance_groups

SHEET = "Appliance Groups"
DATASET = "PLAID"
# (header, source column, display format, width); cells hold the unrounded detector values
COLUMNS = [
    ("Event No.", "event_no", "0", 26),
    ("Timestamp (s)", "time_s", "0.0000", 14),
    ("Event", "event", "@", 8),
    ("ΔP (W)", "dp_w", "0.00", 11),
    ("ΔQ (var)", "dq_var", "0.00", 11),
    ("ΔIrms (A)", "dirms_a", "0.0000", 11),
    ("Detector status", "status", "@", 48),
    ("Confidence", "confidence", "@", 12),
    ("Grouping decision", "decision", "@", 60),
]
_BOLD, _TITLE = Font(bold=True), Font(bold=True, size=12)
_FILL = PatternFill("solid", fgColor="DDE6F0")


def next_test_number(directory: Path) -> int:
    """One more than the highest existing test number. Gaps are not reused, so a number stays unique."""
    found = [re.fullmatch(r"test_(\d{4,})\.xlsx", p.name, re.IGNORECASE) for p in Path(directory).glob("*")]
    return max((int(m.group(1)) for m in found if m), default=0) + 1


def _build(test_number, recording_id, duration_s, sampling_rate, grouped: pd.DataFrame) -> Workbook:
    groups = appliance_groups(grouped)
    unassigned = grouped[grouped["appliance_id"] == UNASSIGNED]
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    for label, value in (
        ("Test number", test_number), ("Recording ID", recording_id), ("Dataset", DATASET),
        ("Recording duration (s)", duration_s), ("Sampling rate (Hz)", sampling_rate),
        ("Appliance groups", len(groups)), ("Total events", len(grouped)),
        ("Assigned events", len(grouped) - len(unassigned)), ("Unassigned events", len(unassigned)),
    ):
        ws.append([label, value])
        ws.cell(ws.max_row, 1).font = _BOLD
        ws.cell(ws.max_row, 2).alignment = Alignment(horizontal="left")

    sections = [(f"{app} (confidence: {conf})", rows) for app, conf, rows in groups] + [(UNASSIGNED, unassigned)]
    for title, rows in sections:
        ws.append([])
        ws.append([title])
        ws.cell(ws.max_row, 1).font = _TITLE
        ws.append([c[0] for c in COLUMNS])
        for cell in ws[ws.max_row]:
            cell.font, cell.fill = _BOLD, _FILL
        for record in rows[[c[1] for c in COLUMNS]].itertuples(index=False):
            ws.append([None if pd.isna(x) or x == "" else x for x in record])
            for cell, (_, _, number_format, _) in zip(ws[ws.max_row], COLUMNS):
                cell.number_format = number_format
                cell.alignment = Alignment(vertical="top", wrap_text=True, horizontal="left")
        if rows.empty:
            ws.append(["None"])
    for k, (_, _, _, width) in enumerate(COLUMNS):
        ws.column_dimensions["ABCDEFGHI"[k]].width = width
    return wb


def write_workbook(directory: str | Path, recording_id, duration_s: float, sampling_rate: float,
                   grouped: pd.DataFrame) -> Path:
    """Write the next free test_NNNN.xlsx in directory and return its path; never overwrites a file."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    while True:
        number = next_test_number(directory)
        buffer = BytesIO()
        _build(number, recording_id, duration_s, sampling_rate, grouped).save(buffer)
        path = directory / f"test_{number:04d}.xlsx"
        try:
            with open(path, "xb") as f:  # fails if another run took the number meanwhile
                f.write(buffer.getvalue())
            return path
        except FileExistsError:
            continue
