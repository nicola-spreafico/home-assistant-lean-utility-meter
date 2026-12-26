"""Tests for the history import, runnable without a Home Assistant install.

Only the few Home Assistant names the modules import are stubbed; the recorder
is a dictionary. This checks the arithmetic and the periods chosen, it is not a
full Home Assistant integration test.

Run with: python3 -m unittest discover tests
"""

import asyncio
import importlib
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")
NOW = datetime(2026, 12, 26, 18, 0, tzinfo=ROME)
STORE: dict[str, list[dict]] = {}
WRITTEN: list[dict] = []


def _module(name, **attrs):
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    mod.__path__ = []
    sys.modules[name] = mod
    return mod


def _during_period(hass, start, end, ids, period, units, kinds):
    return {
        i: [
            {**r, "start": r["start"].timestamp()}
            for r in STORE.get(i, [])
            if r["start"] >= start and (end is None or r["start"] < end)
        ]
        for i in ids
    }


def _import(hass, metadata, rows):
    WRITTEN[:] = [dict(r) for r in rows]


class _Recorder:
    async def async_add_executor_job(self, func, *args):
        return func(*args)


def _load():
    dt = _module(
        "homeassistant.util.dt",
        as_local=lambda d: d.astimezone(ROME),
        as_utc=lambda d: d.astimezone(timezone.utc),
        utcnow=lambda: NOW.astimezone(timezone.utc),
        now=lambda: NOW,
        parse_datetime=datetime.fromisoformat,
        DEFAULT_TIME_ZONE=ROME,
        get_default_time_zone=lambda: ROME,
    )
    _module("homeassistant")
    _module("homeassistant.util", dt=dt)
    _module("homeassistant.core", ServiceResponse=dict)
    _module("homeassistant.components")
    _module("homeassistant.components.recorder", get_instance=lambda hass: _Recorder())
    _module(
        "homeassistant.components.recorder.models",
        StatisticData=dict,
        StatisticMetaData=dict,
        StatisticMeanType=types.SimpleNamespace(NONE=0),
    )
    _module(
        "homeassistant.components.recorder.statistics",
        async_import_statistics=_import,
        statistics_during_period=_during_period,
    )
    root = Path(__file__).resolve().parents[1] / "custom_components/lean_utility_meter"
    for name, path in (("lean", root), ("lean.services", root / "services")):
        _module(name).__path__ = [str(path)]
    return (
        importlib.import_module("lean.util"),
        importlib.import_module("lean.services.import_history"),
    )


util, service = _load()


def at(y, m, d=1, h=0):
    return datetime(y, m, d, h, tzinfo=ROME).astimezone(timezone.utc)


def row(start, state, total):
    return {"start": start, "state": float(state), "sum": float(total)}


def changes(rows):
    prev, out = 0.0, []
    for r in sorted(rows, key=lambda r: r["start"]):
        out.append(round(r["sum"] - prev, 6))
        prev = r["sum"]
    return out


def snapshot_months(values):
    """A monthly snapshot: copies the value in the last hour, then holds it."""
    rows, held, base = [], 0.0, 0.0
    for (y, m), value in values:
        t, end = at(y, m), at(y + m // 12, m % 12 + 1)
        while t < end:
            if t == end - timedelta(hours=1):
                held = value
            rows.append(row(t, held, base + held))
            t += timedelta(hours=1)
    return rows


class ImportHistoryTests(unittest.TestCase):
    def setUp(self):
        STORE.clear()
        WRITTEN.clear()

    def run_import(self, cycle="monthly", closing=False, source="sensor.old"):
        meter = types.SimpleNamespace(
            entity_id="sensor.new", _cycle=cycle, hass=None, name="new",
            unit_of_measurement="kWh",
        )
        return asyncio.run(service.async_import_history(meter, source, closing))

    def test_empty_target_keeps_source_sums(self):
        STORE["sensor.old"] = [row(at(2026, 9, 30, 23), 10, 110), row(at(2026, 10, 31, 23), 7, 117)]
        self.assertEqual(self.run_import()["status"], "success")
        self.assertEqual([r["sum"] for r in WRITTEN], [110, 117])
        self.assertEqual([r["start"] for r in WRITTEN], [at(2026, 9), at(2026, 10)])

    def test_snapshot_source_uses_closing_values(self):
        months = [((2026, 8), 9.0), ((2026, 9), 10.7), ((2026, 10), 18.7), ((2026, 11), 11.5)]
        STORE["sensor.old"] = snapshot_months(months)
        self.run_import(closing=True)
        self.assertEqual([r["state"] for r in WRITTEN], [v for _, v in months])
        self.assertEqual(changes(WRITTEN), [v for _, v in months])

    def test_default_mode_misreads_a_snapshot_source(self):
        """Documents why use_closing_state exists."""
        STORE["sensor.old"] = snapshot_months([((2026, 10), 18.7), ((2026, 11), 11.5)])
        self.run_import()
        self.assertEqual(WRITTEN[-1]["state"], 18.7)

    def test_existing_periods_are_kept_and_joined(self):
        STORE["sensor.old"] = snapshot_months([((2026, 9), 10.7), ((2026, 10), 18.7), ((2026, 11), 11.5)])
        STORE["sensor.new"] = [row(at(2026, 11), 9.8, 9.8), row(at(2026, 12), 16.3, 26.1)]
        result = self.run_import(closing=True)
        self.assertEqual((result["imported_points"], result["existing_points"]), (2, 2))
        self.assertEqual([r["state"] for r in WRITTEN], [10.7, 18.7, 9.8, 16.3])
        self.assertEqual(changes(WRITTEN), [10.7, 18.7, 9.8, 16.3])

    def test_yearly_with_only_the_running_year(self):
        STORE["sensor.old"] = [row(at(2025, 12, 31, 23), 171.0, 171.0), row(at(2026, 5), 40, 211)]
        STORE["sensor.new"] = [row(at(2026, 1), 26.1, 26.1)]
        self.run_import(cycle="yearly", closing=True)
        self.assertEqual([r["state"] for r in WRITTEN], [171.0, 26.1])
        self.assertEqual(changes(WRITTEN), [171.0, 26.1])

    def test_running_cycle_is_never_imported(self):
        STORE["sensor.old"] = [row(at(2026, 11, 30, 23), 5, 5), row(at(2026, 12, 20), 3, 8)]
        self.run_import(closing=True)
        self.assertEqual([r["start"] for r in WRITTEN], [at(2026, 11)])

    def test_running_again_changes_nothing(self):
        STORE["sensor.old"] = snapshot_months([((2026, 10), 18.7), ((2026, 11), 11.5)])
        STORE["sensor.new"] = [row(at(2026, 12), 16.3, 16.3)]
        self.run_import(closing=True)
        STORE["sensor.new"] = [dict(r) for r in WRITTEN]
        WRITTEN.clear()
        self.assertEqual(self.run_import(closing=True)["status"], "no_data")
        self.assertEqual(WRITTEN, [])

    def test_daily_across_the_clock_change(self):
        days = [at(2026, 10, 24, 23), at(2026, 10, 25, 23), at(2026, 10, 26, 23)]
        STORE["sensor.old"] = [row(t, v, 0) for t, v in zip(days, (1.0, 2.0, 3.0))]
        self.run_import(cycle="daily", closing=True)
        self.assertEqual([r["start"] for r in WRITTEN], [at(2026, 10, 24), at(2026, 10, 25), at(2026, 10, 26)])
        self.assertEqual(changes(WRITTEN), [1.0, 2.0, 3.0])

    def test_incomplete_target_rows_block(self):
        STORE["sensor.old"] = [row(at(2026, 9, 30, 23), 1, 1)]
        STORE["sensor.new"] = [{"start": at(2026, 11), "state": None, "sum": 1.0}]
        self.assertEqual(self.run_import()["status"], "blocked")
        self.assertEqual(WRITTEN, [])

    def test_source_equal_to_target_is_refused(self):
        self.assertEqual(self.run_import(source="sensor.new")["status"], "error")


if __name__ == "__main__":
    unittest.main()
