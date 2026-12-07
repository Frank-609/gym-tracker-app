"""Progressive-overload analysis: PRs, stalls, weekly volume and next-session advice.

Load types (Exercises tab):
  external   : weight_kg is the whole load (bars, dumbbells, machines)
  bodyweight : the load is bodyweight + weight_kg (dip belt, plate held)
  reps       : no load to speak of; progress is measured in reps (plus the Log's setting)

Progress is compared with the Epley estimated 1RM, which rises with load and with
reps. It is only *shown* for external lifts: for bodyweight movements it is a
trend indicator, not a weight anyone could lift once.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

from .config import TIMEZONE, local_time
from .parsing import SetEntry, Target, Workbook

STALL_WEEKS = 3                  # weeks without a new best before a lift counts as stalled
SESSION_DAY_OFFSETS = (0, 1, 2)  # day 1/2/3 = Tuesday/Wednesday/Thursday when the week starts on Tuesday


def estimated_1rm(load_kg: float, reps: int) -> float | None:
    """Epley: load × (1 + reps / 30)."""
    if load_kg <= 0 or reps <= 0:
        return None
    return round(load_kg * (1 + reps / 30), 1)


def weight_step(weight_kg: float) -> float:
    """Smallest sensible jump: 2.5 kg on bars and machines, 1 kg on light dumbbells."""
    return 2.5 if weight_kg >= 20 else 1.0


def current_week(program_start: dt.date, today: dt.date) -> int:
    return max(1, (today - program_start).days // 7 + 1)


def session_date(program_start: dt.date, week: int, day: int) -> dt.date:
    return program_start + dt.timedelta(days=7 * (week - 1) + SESSION_DAY_OFFSETS[day - 1])


@dataclass
class Loads:
    load_types: dict[str, str] = field(default_factory=dict)
    bodyweight_kg: float = 75.0

    def kind(self, exercise: str) -> str:
        return self.load_types.get(exercise, "external")

    def score(self, s: SetEntry) -> float | None:
        """How good a set is: e1RM of the total load, or the rep count for reps-only work."""
        kind = self.kind(s.exercise)
        if kind == "reps":
            return float(s.reps)
        load = s.weight_kg + (self.bodyweight_kg if kind == "bodyweight" else 0)
        return estimated_1rm(load, s.reps)

    def total_load(self, s: SetEntry) -> float:
        """Load counted in tonnage (0 for reps-only exercises)."""
        kind = self.kind(s.exercise)
        if kind == "reps":
            return 0.0
        return s.weight_kg + (self.bodyweight_kg if kind == "bodyweight" else 0)

    def label(self, exercise: str, added_kg: float) -> str:
        kind = self.kind(exercise)
        if kind == "external":
            return f"{added_kg:g} kg"
        return f"BW + {added_kg:g} kg" if added_kg else "BW"

    def describe(self, s: SetEntry) -> str:
        return f"{self.label(s.exercise, s.weight_kg)} × {s.reps}" + (f" ({s.setting})" if s.setting else "")


def personal_records(sets: list[SetEntry], muscles: dict[str, str], loads: Loads) -> list[dict]:
    """Per exercise: heaviest set, and best set by score (e1RM, or reps)."""
    heaviest: dict[str, SetEntry] = {}
    best: dict[str, tuple[float, SetEntry]] = {}
    for s in sorted(sets, key=lambda s: (s.date, s.set_no)):
        h = heaviest.get(s.exercise)
        if h is None or (s.weight_kg, s.reps) >= (h.weight_kg, h.reps):
            heaviest[s.exercise] = s
        score = loads.score(s)
        if score is None:
            continue
        old = best.get(s.exercise)
        # Equalling a record is not a new record, unless it was done on a different
        # (harder) setting, e.g. the same 7 leg raises with the bench one notch lower.
        if old is None or score > old[0] or (score == old[0] and s.setting != old[1].setting):
            best[s.exercise] = (score, s)

    records = []
    for exercise, h in heaviest.items():
        score, b = best.get(exercise, (None, h))
        records.append({
            "exercise": exercise,
            "muscle": muscles.get(exercise, "Other"),
            "heaviest": loads.describe(h),
            "best_set": loads.describe(b),
            "e1rm_kg": score if loads.kind(exercise) == "external" else None,
            "date": b.date.isoformat(),
        })
    return sorted(records, key=lambda r: (r["muscle"], r["exercise"]))


def stalls(sets: list[SetEntry], loads: Loads) -> list[dict]:
    """Lifts whose best weekly score has not improved for STALL_WEEKS weeks.
    A new machine/bench setting changes the difficulty, so the count restarts."""
    weekly: dict[str, dict[int, tuple[float, SetEntry]]] = defaultdict(dict)
    for s in sets:
        score = loads.score(s)
        if score is not None and score > weekly[s.exercise].get(s.week, (-1.0, s))[0]:
            weekly[s.exercise][s.week] = (score, s)

    result = []
    for exercise, by_week in weekly.items():
        best, best_set, flat, setting = -1.0, None, 0, None
        for week in sorted(by_week):
            score, s = by_week[week]
            if s.setting != setting:
                best, flat, setting = -1.0, 0, s.setting
            if score > best:
                best, best_set, flat = score, s, 0
            else:
                flat += 1
        if flat >= STALL_WEEKS:
            result.append({"exercise": exercise, "weeks_flat": flat, "best_set": loads.describe(best_set)})
    return sorted(result, key=lambda r: -r["weeks_flat"])


def weekly_volume(sets: list[SetEntry], muscles: dict[str, str], loads: Loads) -> list[dict]:
    """Working sets and tonnage (load × reps) per week and muscle group."""
    vol: dict[tuple[int, str], dict] = {}
    for s in sets:
        muscle = muscles.get(s.exercise, "Other")
        row = vol.setdefault((s.week, muscle), {"week": s.week, "muscle": muscle, "sets": 0, "tonnage_kg": 0.0})
        row["sets"] += 1
        row["tonnage_kg"] += loads.total_load(s) * s.reps
    return [vol[k] for k in sorted(vol)]


def advice(last_sets: list[SetEntry], last_target: Target | None, target: Target, loads: Loads) -> str:
    """The program's rule: if the last set beats the target by 2+ reps, make it harder next time."""
    ex = target.exercise
    if not last_sets:
        if target.weight_kg is None:
            return f"No history yet: choose a weight you can lift {target.reps} times."
        return f"No history yet: start at {loads.label(ex, target.weight_kg)}."
    last = max(last_sets, key=lambda s: s.set_no)
    goal = last_target.reps if last_target else target.reps
    kind = loads.kind(ex)
    setting = f" (last setting: {last.setting})" if last.setting else ""

    if last.reps >= goal + 2:
        if kind == "reps":
            return f"Last set beat the target by {last.reps - goal} reps: make it harder{setting}."
        heavier = last.weight_kg + (2.5 if kind == "bodyweight" else weight_step(last.weight_kg))
        return f"Last set beat the target by {last.reps - goal} reps: go up to {loads.label(ex, heavier)}."
    if last.reps >= goal:
        if kind != "reps" and (target.weight_kg or 0) > last.weight_kg:
            return f"Target hit: the program moves you up to {loads.label(ex, target.weight_kg)}."
        if target.reps > goal:
            return f"Target hit: the program now asks for {target.reps} reps at {loads.label(ex, last.weight_kg)}."
        return f"Target hit: stay at {loads.label(ex, last.weight_kg)}, aim for +1 rep on the last set{setting}."
    return f"Missed the target last time ({last.reps}/{goal} reps): repeat {loads.label(ex, last.weight_kg)}{setting}."


def next_session(wb: Workbook, program_start: dt.date, loads: Loads) -> dict | None:
    """The first planned session after the last one logged, with targets and advice.
    A skipped session is not asked for again once a later one is logged."""
    done = {(s.week, s.day) for s in wb.sets}
    last = max(done, default=None)
    planned = sorted({(t.week, t.day) for t in wb.targets})
    upcoming = next((wd for wd in planned if wd not in done and (last is None or wd > last)), None)
    if upcoming is None:
        return None
    targets_by = {(t.week, t.exercise): t for t in wb.targets}
    items = []
    for t in sorted((t for t in wb.targets if (t.week, t.day) == upcoming), key=lambda t: t.slot):
        history = [s for s in wb.sets if s.exercise == t.exercise]
        last_date = max((s.date for s in history), default=None)
        last_sets = [s for s in history if s.date == last_date]
        last = max(last_sets, key=lambda s: s.set_no) if last_sets else None
        items.append({
            "slot": t.slot,
            "exercise": t.exercise,
            "target": f"{t.sets} × {t.reps}" + ("" if t.weight_kg is None else
                                                f" @ {loads.label(t.exercise, t.weight_kg)}"),
            "last": f"{len(last_sets)} sets, last {loads.describe(last)}" if last else "-",
            "advice": advice(last_sets, targets_by.get((last.week, t.exercise)) if last else None, t, loads),
        })
    week, day = upcoming
    return {"week": week, "day": day, "date": session_date(program_start, week, day).isoformat(), "items": items}


def data_warnings(wb: Workbook, program_start: dt.date) -> list[str]:
    """Parser warnings, plus sessions whose week number does not match their date."""
    warnings = list(wb.warnings)
    for week, day, date in sorted({(s.week, s.day, s.date) for s in wb.sets}):
        if current_week(program_start, date) != week:
            warnings.append(f"{date.isoformat()} is in week {current_week(program_start, date)} of the program, "
                            f"but the Log says week {week} (day {day}). Check the week column.")
    return warnings


def summarize(wb: Workbook, program_start: dt.date, today: dt.date, bodyweight_kg: float) -> dict:
    loads = Loads(wb.load_types, bodyweight_kg)
    week_now = current_week(program_start, today)
    this_week = [s for s in wb.sets if s.week == week_now]
    this_week_dates = {s.date.isoformat() for s in this_week}
    prs = personal_records(wb.sets, wb.muscles, loads)
    volume = weekly_volume(wb.sets, wb.muscles, loads)
    return {
        "generated_at": dt.datetime.now(TIMEZONE).isoformat(timespec="seconds"),
        "program_start": program_start.isoformat(),
        "current_week": week_now,
        "totals": {
            "sessions": len({(s.week, s.day) for s in wb.sets}),
            "sets": len(wb.sets),
            "sets_this_week": len(this_week),
            "tonnage_kg": round(sum(v["tonnage_kg"] for v in volume)),
        },
        "prs": prs,
        "new_prs_this_week": [p for p in prs if p["date"] in this_week_dates],
        "stalls": stalls(wb.sets, loads),
        "volume": volume,
        "next_session": next_session(wb, program_start, loads),
        "warnings": data_warnings(wb, program_start),
        "live": {"colour": wb.live.colour, "message": wb.live.message} if wb.live else None,
    }


def weekly_report_markdown(summary: dict) -> str:
    """The weekly report file kept in Blob storage next to latest.json."""
    week = summary["current_week"]
    lines = [f"# Overload Coach: week {week} report", "",
             f"Generated {local_time(summary['generated_at'])} · program started {summary['program_start']}", "",
             f"- Sessions logged: {summary['totals']['sessions']}",
             f"- Sets this week: {summary['totals']['sets_this_week']}", "", "## New PRs this week"]
    lines += [f"- {p['exercise']}: {p['best_set']}" + (f" (e1RM {p['e1rm_kg']:g} kg)" if p["e1rm_kg"] else "")
              for p in summary["new_prs_this_week"]] or ["- none"]
    lines += ["", "## Stalled lifts"]
    lines += [f"- {s['exercise']}: {s['weeks_flat']} weeks without progress (best {s['best_set']})"
              for s in summary["stalls"]] or ["- none"]
    lines += ["", f"## Volume per muscle group (week {week})"]
    lines += [f"- {v['muscle']}: {v['sets']} sets, {v['tonnage_kg']:,.0f} kg"
              for v in summary["volume"] if v["week"] == week] or ["- nothing logged"]
    if nxt := summary["next_session"]:
        lines += ["", f"## Next session: week {nxt['week']}, day {nxt['day']} ({nxt['date']})"]
        lines += [f"- {i['slot']} {i['exercise']}: {i['target']}. {i['advice']}" for i in nxt["items"]]
    if summary["warnings"]:
        lines += ["", "## Data checks"] + [f"- {w}" for w in summary["warnings"]]
    return "\n".join(lines) + "\n"
