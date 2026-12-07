import datetime as dt
import io
from pathlib import Path

import openpyxl
import pytest
from conftest import day, make_workbook

from overload.parsing import WorkbookError, read_workbook, to_number


@pytest.mark.parametrize("raw, expected", [("17,5", 17.5), (" 10 ", 10.0), (20, 20.0), ("", None), (None, None),
                                           ("abc", None)])
def test_to_number_accepts_comma_decimals_and_text(raw, expected):
    assert to_number(raw) == expected


def test_reads_all_three_tabs(workbook):
    wb = read_workbook(workbook)
    assert len(wb.sets) == 11
    assert wb.sets[0].exercise == "Bench" and wb.sets[0].weight_kg == 60
    assert {(t.week, t.exercise) for t in wb.targets} >= {(4, "Bench"), (4, "Dips")}
    assert wb.load_types == {"Bench": "external", "Dips": "bodyweight", "Leg raises": "reps"}
    assert wb.sets[-1].setting == "bench -2"


def test_half_typed_rows_are_skipped():
    data = make_workbook([[day(1), 1, 1, "Bench", 1, 8, 60],
                          [day(1), 1, 1, "Bench", 2, None, 60],   # reps not typed yet
                          [None] * 7])
    assert len(read_workbook(data).sets) == 1


@pytest.mark.parametrize("cell", [dt.date(2026, 12, 1), dt.datetime(2026, 12, 1, 0, 0), "2026-12-01", "01/12/2026",
                                  "01.12.2026", 46357])
def test_dates_typed_on_a_phone(cell):
    wb = read_workbook(make_workbook([[cell, 8, 1, "Bench", 1, 8, 60]]))
    assert wb.sets[0].date == dt.date(2026, 12, 1) and not wb.warnings


def test_planned_rows_without_reps_are_silent_and_bad_rows_are_reported():
    data = make_workbook([[day(8), 8, 1, "Bench", 1, None, 80],      # planned, not done yet: silent
                          [day(8), 8, 1, "Bench", 2, 8, None],       # reps typed, weight missing
                          ["soon", 8, 1, "Bench", 3, 8, 80],         # not a date
                          [day(8), 8, 4, "Bench", 1, 8, 80],         # day 4 does not exist
                          [day(8), 8, 1, "Bench", 1, 8, -5]])        # negative added load
    wb = read_workbook(data)
    assert wb.sets == []
    assert [w.split(":")[0] for w in wb.warnings] == ["Log row 3", "Log row 4", "Log row 5", "Log row 6"]


def test_duplicate_set_keeps_the_last_row():
    wb = read_workbook(make_workbook([[day(1), 1, 1, "Bench", 1, 8, 60], [day(1), 1, 1, "Bench", 1, 9, 60]]))
    assert [s.reps for s in wb.sets] == [9]
    assert "Kept row 3" in wb.warnings[0]


def test_unknown_exercise_is_reported(workbook):
    data = make_workbook([[day(1), 1, 1, "Bench prss", 1, 8, 60]], exercises={"Bench": ("Chest", "external")})
    assert "Bench prss" in read_workbook(data).warnings[0]


def test_rejects_non_xlsx():
    with pytest.raises(WorkbookError):
        read_workbook(b"not a spreadsheet")


def test_rejects_workbook_without_log_tab():
    buf = io.BytesIO()
    openpyxl.Workbook().save(buf)
    with pytest.raises(WorkbookError, match="Log"):
        read_workbook(buf.getvalue())


def test_real_sample_workbook():
    wb = read_workbook((Path(__file__).parent.parent / "sample-data" / "training-log.xlsx").read_bytes())
    assert len(wb.sets) == 602 and max(s.week for s in wb.sets) == 7
    assert max(t.week for t in wb.targets) == 8
    assert all(s.exercise in wb.muscles for s in wb.sets)
    assert all(s.weight_kg >= 0 for s in wb.sets)  # weight_kg = added load, never negative
    assert {s.weight_kg for s in wb.sets if s.exercise == "Dips"} == {5, 10}
    assert {t.weight_kg for t in wb.targets if t.exercise == "Pec deck" and t.week == 6} == {59}  # typo 66 fixed
    targets = {(t.week, t.day, t.exercise): (t.reps, t.weight_kg) for t in wb.targets}
    assert all((s.reps, s.weight_kg) == targets[s.week, s.day, s.exercise] for s in wb.sets)  # Log and Program agree
    assert wb.warnings == []  # the 96 planned week-8 rows (no reps yet) are skipped silently


def _with(log_rows, edit=None, **tabs) -> bytes:
    """make_workbook, then an optional change to the openpyxl workbook (add or remove tabs)."""
    data = make_workbook(log_rows, **tabs)
    if edit is None:
        return data
    wb = openpyxl.load_workbook(io.BytesIO(data))
    edit(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_rpe_out_of_range_is_dropped_but_the_set_is_kept():
    wb = read_workbook(make_workbook([[day(1), 1, 1, "Bench", 1, 8, 60, 55]]))
    assert len(wb.sets) == 1 and wb.sets[0].rpe is None
    assert "rpe must be between 1 and 10" in wb.warnings[0]


def test_missing_program_and_exercises_tabs_are_reported():
    def drop(wb):
        wb.remove(wb["Program"])
        wb.remove(wb["Exercises"])
    wb = read_workbook(_with([[day(1), 1, 1, "Bench", 1, 8, 60]], drop))
    assert len(wb.sets) == 1
    assert any("no Program tab" in w for w in wb.warnings) and any("no Exercises tab" in w for w in wb.warnings)


def test_dashboard_settings_tab():
    def live(colour, message, tab="Dashboard Settings"):
        def edit(wb):
            ws = wb.create_sheet(tab)
            ws["A1"], ws["B1"], ws["A2"], ws["B2"] = "colour", colour, "message", message
        return edit
    row = [[day(1), 1, 1, "Bench", 1, 8, 60]]
    assert read_workbook(make_workbook(row)).live is None  # the tab is optional
    ok = read_workbook(_with(row, live("Green ", "hello from the gym")))
    assert (ok.live.colour, ok.live.message, ok.warnings) == ("green", "hello from the gym", [])
    assert read_workbook(_with(row, live("red", "hi", tab="Live"))).live.colour == "red"  # old tab name
    empty = read_workbook(_with(row, live(None, "hi")))
    assert (empty.live.colour, empty.warnings) == ("blue", [])
    bad = read_workbook(_with(row, live("<script>", "x" * 500)))
    assert bad.live.colour == "blue" and len(bad.live.message) == 140
    assert "Dashboard Settings tab: colour '<script>' is not one of" in bad.warnings[0]


def test_a_planned_exercise_can_have_no_weight():
    data = make_workbook([], program={1: [("A1", "Bench", 3, 8, None)]})
    assert [(t.exercise, t.weight_kg) for t in read_workbook(data).targets] == [("Bench", None)]
