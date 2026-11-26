import datetime as dt
import io

import openpyxl
import pytest

from overload.config import Settings

START = dt.date(2026, 10, 13)   # a Tuesday, like the real replayed program
TODAY = dt.date(2026, 10, 29)   # Thursday of week 3


def day(week: int) -> dt.date:
    return START + dt.timedelta(days=7 * (week - 1))


def make_workbook(log_rows, program=None, exercises=None) -> bytes:
    """A small workbook with the same three tabs and layout as the real one."""
    wb = openpyxl.Workbook()
    prog = wb.active
    prog.title = "Program"
    for week, rows in (program or {}).items():
        top = 3 + (week - 1) * 18
        prog.cell(top, 1, f"Week\n{week}")
        for i, (slot, exercise, sets, reps, weight) in enumerate(rows):
            for column, value in zip((2, 3, 5, 6, 10), (slot, exercise, sets, reps, weight), strict=True):
                prog.cell(top + i, column, value)  # day 1 block: B slot, C exercise, E sets, F reps, J weight
    log = wb.create_sheet("Log")
    log.append(["date", "week", "day", "exercise", "set", "reps", "weight_kg", "rpe", "setting", "notes"])
    for row in log_rows:
        log.append(row)
    ex = wb.create_sheet("Exercises")
    ex.append(["exercise", "muscle_group", "load_type"])
    for name, (group, load_type) in (exercises or {}).items():
        ex.append([name, group, load_type])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def workbook() -> bytes:
    """Bench over 3 weeks (week 3: last set beats the 8-rep target by 2), plus one
    bodyweight and one reps-only exercise."""
    log = []
    for week, (weight, last_reps) in enumerate([(60, 8), (62.5, 8), (62.5, 10)], start=1):
        for s in (1, 2, 3):
            log.append([day(week), week, 1, "Bench", s, last_reps if s == 3 else 8, weight, 8])
    log.append([day(1), 1, 1, "Dips", 1, 8, 5, 9])
    log.append([day(1), 1, 1, "Leg raises", 1, 6, 0, 9, "bench -2"])
    program = {w: [("A1", "Bench", 3, 8, 60 if w == 1 else 62.5), ("A2", "Dips", 1, 8, 5),
                   ("A3", "Leg raises", 1, 6, 0)] for w in range(1, 5)}
    exercises = {"Bench": ("Chest", "external"), "Dips": ("Triceps", "bodyweight"), "Leg raises": ("Abs", "reps")}
    return make_workbook(log, program, exercises)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(local_data_dir=str(tmp_path / "data"), program_start=START, bodyweight_kg=75)
