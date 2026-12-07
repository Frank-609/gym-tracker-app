import datetime as dt

from conftest import START, TODAY, day

from overload import analysis
from overload.parsing import SetEntry, Target, read_workbook

LOADS = analysis.Loads({"Dips": "bodyweight", "Leg raises": "reps"}, bodyweight_kg=75)


def bench(week, reps, weight, set_no=1):
    return SetEntry(day(week), week, 1, "Bench", set_no, reps, weight)


def test_epley():
    assert analysis.estimated_1rm(100, 10) == 133.3
    assert analysis.estimated_1rm(0, 10) is None


def test_weeks_and_session_dates():
    assert analysis.current_week(START, START) == 1
    assert analysis.current_week(START, dt.date(2026, 11, 26)) == 7
    assert analysis.session_date(START, 8, 3) == dt.date(2026, 12, 3)


def test_load_types():
    dips = SetEntry(day(1), 1, 1, "Dips", 1, 8, 5)
    assert LOADS.score(dips) == analysis.estimated_1rm(80, 8)   # bodyweight + belt
    assert LOADS.describe(dips) == "BW + 5 kg × 8"
    raises = SetEntry(day(1), 1, 1, "Leg raises", 1, 7, 0, setting="bench -3")
    assert LOADS.score(raises) == 7 and LOADS.total_load(raises) == 0
    assert LOADS.describe(raises) == "BW × 7 (bench -3)"


def test_personal_records():
    prs = analysis.personal_records([bench(1, 10, 60), bench(2, 5, 70), bench(3, 6, 70)], {"Bench": "Chest"}, LOADS)
    assert prs == [{"exercise": "Bench", "muscle": "Chest", "heaviest": "70 kg × 6", "best_set": "70 kg × 6",
                    "e1rm_kg": 84.0, "date": day(3).isoformat()}]
    dips = analysis.personal_records([SetEntry(day(1), 1, 1, "Dips", 1, 8, 5)], {}, LOADS)
    assert dips[0]["e1rm_kg"] is None  # not shown for bodyweight movements


def test_stalls():
    sets = [bench(1, 8, 60), bench(2, 8, 60), bench(3, 8, 60), bench(4, 7, 60)]
    assert analysis.stalls(sets, LOADS) == [{"exercise": "Bench", "weeks_flat": 3, "best_set": "60 kg × 8"}]
    assert analysis.stalls(sets[:3], LOADS) == []


def test_equalling_a_record_is_not_a_new_record():
    prs = analysis.personal_records([bench(1, 8, 60), bench(2, 8, 60)], {}, LOADS)
    assert prs[0]["date"] == day(1).isoformat()


def test_tie_goes_to_the_later_set():
    sets = [SetEntry(day(1), 1, 1, "Leg raises", 1, 7, 0, setting="bench -2"),
            SetEntry(day(2), 2, 1, "Leg raises", 1, 7, 0, setting="bench -3")]
    assert analysis.personal_records(sets, {}, LOADS)[0]["best_set"] == "BW × 7 (bench -3)"


def test_new_setting_restarts_stall_count():
    sets = [SetEntry(day(w), w, 1, "Leg raises", 1, 7, 0, setting="bench -2" if w < 3 else "bench -3")
            for w in range(1, 6)]
    assert analysis.stalls(sets, LOADS) == []


def test_advice_follows_the_two_extra_reps_rule():
    t = Target(1, 1, "A1", "Bench", 3, 8, 60)
    assert "go up to 62.5 kg" in analysis.advice([bench(1, 8, 60, 1), bench(1, 10, 60, 2)], t, t, LOADS)
    assert "stay at 60 kg" in analysis.advice([bench(1, 9, 60)], t, t, LOADS)
    more_reps = Target(2, 1, "A1", "Bench", 3, 10, 60)
    assert "now asks for 10 reps at 60 kg" in analysis.advice([bench(1, 8, 60)], t, more_reps, LOADS)
    assert "repeat 60 kg" in analysis.advice([bench(1, 6, 60)], t, t, LOADS)
    light = Target(1, 1, "A2", "Raise", 3, 10, 9)
    assert "go up to 10 kg" in analysis.advice([SetEntry(day(1), 1, 1, "Raise", 1, 12, 9)], light, light, LOADS)
    dips = Target(1, 1, "E1", "Dips", 2, 6, 5)
    assert "go up to BW + 7.5 kg" in analysis.advice([SetEntry(day(1), 1, 1, "Dips", 1, 8, 5)], dips, dips, LOADS)
    raises = Target(1, 1, "A2", "Leg raises", 3, 5, 0)
    last = [SetEntry(day(1), 1, 1, "Leg raises", 1, 7, 0, setting="bench -3")]
    assert "make it harder (last setting: bench -3)" in analysis.advice(last, raises, raises, LOADS)


def test_summary(workbook):
    summary = analysis.summarize(read_workbook(workbook), START, TODAY, 75)
    assert summary["current_week"] == 3
    nxt = summary["next_session"]
    assert (nxt["week"], nxt["day"], nxt["date"]) == (4, 1, "2026-11-03")
    assert "go up to 65 kg" in next(i for i in nxt["items"] if i["exercise"] == "Bench")["advice"]
    assert {"week": 3, "muscle": "Chest", "sets": 3, "tonnage_kg": 62.5 * 26} in summary["volume"]
    assert [p["exercise"] for p in summary["new_prs_this_week"]] == ["Bench"]
    assert "## Next session" in analysis.weekly_report_markdown(summary)


def test_week_that_does_not_match_the_date_is_reported():
    from overload.parsing import Workbook
    wb = Workbook(sets=[SetEntry(day(8), 7, 1, "Bench", 1, 8, 60)], targets=[])
    assert "week 8 of the program, but the Log says week 7" in analysis.data_warnings(wb, START)[0]


def test_a_skipped_session_is_not_asked_for_again():
    from overload.parsing import Workbook
    targets = [Target(w, 1, "A1", "Bench", 3, 8, 60) for w in (1, 2, 3)]
    sets = [SetEntry(day(w), w, 1, "Bench", 1, 8, 60) for w in (1, 3)]  # week 2 skipped, week 3 logged
    assert analysis.next_session(Workbook(sets, targets), START, LOADS) is None  # nothing planned after week 3
    targets.append(Target(4, 1, "A1", "Bench", 3, 8, 62.5))
    assert analysis.next_session(Workbook(sets, targets), START, LOADS)["week"] == 4
    nothing_after_week_1 = [s for s in sets if s.week == 1]
    assert analysis.next_session(Workbook(nothing_after_week_1, targets), START, LOADS)["week"] == 2


def test_planned_week_without_weights_still_gives_advice():
    from overload.parsing import Workbook
    sets = [SetEntry(day(1), 1, 1, "Bench", n, reps, 60) for n, reps in ((1, 8), (2, 8), (3, 10))]
    targets = [Target(1, 1, "A1", "Bench", 3, 8, 60), Target(2, 1, "A1", "Bench", 3, 8, None),
               Target(2, 1, "A2", "Pec deck", 2, 12, None)]
    bench, pec_deck = analysis.next_session(Workbook(sets, targets), START, LOADS)["items"]
    assert bench["target"] == "3 × 8" and bench["advice"].endswith("go up to 62.5 kg.")
    assert pec_deck["target"] == "2 × 12" and pec_deck["advice"].startswith("No history yet: choose a weight")
