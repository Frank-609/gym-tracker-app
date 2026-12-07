"""Read the training workbook (the Google Sheet, exported as .xlsx).

Tabs:
  * Log      : one row per working set performed: what the gym session produced
  * Program  : the 8-week × 3-day plan; gives each session's targets
  * Exercises: exercise -> muscle group and load type
  * Dashboard Settings: optional, the colour and the message of the dashboard banner

weight_kg is always the load *added*. For bodyweight exercises 0 means bodyweight
only and 10 means a 10 kg belt or plate on top of it.

A Log row without reps is a set not done yet (the sheet holds planned rows with the
weight pre-filled) and is skipped silently. A row with reps that cannot be used is
skipped too, but reported in Workbook.warnings so the dashboard can show it.
"""

from __future__ import annotations

import datetime as dt
import io
from dataclasses import dataclass, field

import openpyxl
from openpyxl.utils import column_index_from_string as col

LOAD_TYPES = ("external", "bodyweight", "reps")
LOG_COLUMNS = ("date", "week", "day", "exercise", "set", "reps", "weight_kg")  # required; rpe/setting optional

# Program tab layout (the original coach grid): 3 day blocks side by side,
# one block of 18 rows per week starting at row 3.
PROGRAM_COLUMNS = {  # day -> (slot, exercise, working sets, reps, weight)
    1: (col("B"), col("C"), col("E"), col("F"), col("J")),
    2: (col("L"), col("M"), col("O"), col("P"), col("T")),
    3: (col("V"), col("W"), col("Y"), col("Z"), col("AD")),
}
PROGRAM_FIRST_ROW, PROGRAM_WEEK_ROWS = 3, 18


# Optional tab that edits the dashboard banner from the sheet: B1 = a colour, B2 = a short message.
# An empty or unknown colour falls back to the first one. "Live" is the old name of the tab.
SETTINGS_TABS = ("Dashboard Settings", "Live")
LIVE_COLOURS = ("blue", "green", "orange", "red", "purple", "yellow", "pink", "teal", "grey", "black")
LIVE_MESSAGE_MAX = 140


class WorkbookError(ValueError):
    """The file is not a workbook we can understand."""


@dataclass(frozen=True)
class SetEntry:
    date: dt.date
    week: int
    day: int
    exercise: str
    set_no: int
    reps: int
    weight_kg: float
    rpe: float | None = None
    setting: str = ""  # machine/bench setting, e.g. "bench -3"


@dataclass(frozen=True)
class Target:
    week: int
    day: int
    slot: str
    exercise: str
    sets: int
    reps: int
    weight_kg: float | None  # None: the plan leaves the weight open


@dataclass(frozen=True)
class Live:
    colour: str  # one of LIVE_COLOURS
    message: str


@dataclass
class Workbook:
    sets: list[SetEntry]
    targets: list[Target]
    muscles: dict[str, str] = field(default_factory=dict)
    load_types: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)  # data problems to show the user
    live: Live | None = None


def to_number(value) -> float | None:
    """Accept 17.5, '17,5', '10'; anything else is None."""
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_date(value) -> dt.date | None:
    """A date cell, an ISO date (2026-12-01), a European date (01/12/2026) or a spreadsheet serial number."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, int | float) and 20000 < value < 80000:
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(value))
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(text[:10], fmt).date()
        except ValueError:
            pass
    return None


def _whole(value) -> int | None:
    number = to_number(value)
    return int(number) if number is not None and number.is_integer() else None


def _read_log(ws, warnings: list[str]) -> list[SetEntry]:
    rows = ws.iter_rows(values_only=True)
    header = [str(h or "").strip().lower() for h in next(rows, [])]
    missing = [c for c in LOG_COLUMNS if c not in header]
    if missing:
        raise WorkbookError(f"Log tab is missing columns: {', '.join(missing)}")
    idx = {name: header.index(name) for name in header if name}

    def get(row, name):
        return row[idx[name]] if name in idx and idx[name] < len(row) else None

    entries: dict[tuple, tuple[int, SetEntry]] = {}  # (week, day, exercise, set) -> (row number, entry)
    for row_no, row in enumerate(rows, start=2):
        if get(row, "reps") in (None, ""):
            continue  # planned set not done yet (or an empty line)
        date, exercise = _to_date(get(row, "date")), str(get(row, "exercise") or "").strip()
        week, day, set_no, reps = (_whole(get(row, c)) for c in ("week", "day", "set", "reps"))
        weight = to_number(get(row, "weight_kg"))
        problem = (
            "date is missing or not a date" if date is None else
            "exercise is empty" if not exercise else
            "week must be a whole number from 1" if week is None or week < 1 else
            "day must be 1, 2 or 3" if day not in (1, 2, 3) else
            "set must be a whole number from 1" if set_no is None or set_no < 1 else
            "reps must be a whole number, 0 or more" if reps is None or reps < 0 else
            "weight_kg must be a number (0 = bodyweight only)" if weight is None or weight < 0 else None
        )
        if problem:
            warnings.append(f"Log row {row_no}: {problem}. Row ignored.")
            continue
        rpe = to_number(get(row, "rpe"))
        if rpe is not None and not 1 <= rpe <= 10:
            warnings.append(f"Log row {row_no}: rpe must be between 1 and 10. RPE ignored, set kept.")
            rpe = None
        key = (week, day, exercise, set_no)
        if key in entries:
            warnings.append(f"Log rows {entries[key][0]} and {row_no} are both {exercise}, week {week} day {day} "
                            f"set {set_no}. Kept row {row_no}.")
        entries[key] = (row_no, SetEntry(date, week, day, exercise, set_no, reps, weight,
                                         rpe=rpe,
                                         setting=str(get(row, "setting") or "").strip()))
    return [entry for _, entry in entries.values()]


def _read_program(ws) -> list[Target]:
    targets = []
    week = 1
    while (top := PROGRAM_FIRST_ROW + (week - 1) * PROGRAM_WEEK_ROWS) <= ws.max_row and ws.cell(top, 1).value:
        for day, (c_slot, c_ex, c_sets, c_reps, c_weight) in PROGRAM_COLUMNS.items():
            for r in range(top, top + PROGRAM_WEEK_ROWS - 1):
                slot, exercise = ws.cell(r, c_slot).value, ws.cell(r, c_ex).value
                sets, reps = to_number(ws.cell(r, c_sets).value), to_number(ws.cell(r, c_reps).value)
                weight = to_number(ws.cell(r, c_weight).value)
                if slot and exercise and None not in (sets, reps):
                    targets.append(Target(week, day, str(slot), str(exercise).strip(), int(sets), int(reps), weight))
        week += 1
    return targets


def _read_exercises(ws) -> tuple[dict[str, str], dict[str, str]]:
    muscles, load_types = {}, {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row and row[0]:
            name = str(row[0]).strip()
            muscles[name] = str(row[1] or "Other").strip() if len(row) > 1 else "Other"
            kind = str(row[2] or "").strip().lower() if len(row) > 2 else ""
            load_types[name] = kind if kind in LOAD_TYPES else "external"
    return muscles, load_types


def _read_live(ws, warnings: list[str]) -> Live:
    colour = str(ws["B1"].value or "").strip().lower() or LIVE_COLOURS[0]
    if colour not in LIVE_COLOURS:
        warnings.append(f"{ws.title} tab: colour '{colour}' is not one of {', '.join(LIVE_COLOURS)}. "
                        f"Using {LIVE_COLOURS[0]}.")
        colour = LIVE_COLOURS[0]
    return Live(colour, str(ws["B2"].value or "").strip()[:LIVE_MESSAGE_MAX])


def read_workbook(data: bytes) -> Workbook:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # openpyxl raises many different types
        raise WorkbookError(f"Not a readable .xlsx file: {exc}") from exc
    if "Log" not in wb.sheetnames:
        raise WorkbookError("The workbook has no 'Log' tab")
    warnings: list[str] = []
    if "Program" not in wb.sheetnames:
        warnings.append("There is no Program tab: no targets and no advice for the next session.")
    if "Exercises" not in wb.sheetnames:
        warnings.append("There is no Exercises tab: every exercise counts as 'Other', weight_kg as the whole load.")
    muscles, load_types = _read_exercises(wb["Exercises"]) if "Exercises" in wb.sheetnames else ({}, {})
    sets = _read_log(wb["Log"], warnings)
    unknown = sorted({s.exercise for s in sets} - set(muscles))
    if muscles and unknown:
        warnings.append(f"Not on the Exercises tab (counted as 'Other', load 'external'): {', '.join(unknown)}.")
    settings_tab = next((name for name in SETTINGS_TABS if name in wb.sheetnames), None)
    return Workbook(
        sets=sets,
        targets=_read_program(wb["Program"]) if "Program" in wb.sheetnames else [],
        muscles=muscles,
        load_types=load_types,
        warnings=warnings,
        live=_read_live(wb[settings_tab], warnings) if settings_tab else None,
    )
