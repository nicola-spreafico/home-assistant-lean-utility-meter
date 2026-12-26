"""Service: import consolidated history from a source entity (legacy migration)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from homeassistant.components.recorder import get_instance as get_recorder_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.core import ServiceResponse
from homeassistant.util import dt as dt_util

from ..period import get_period_start, normalize_cycle
from ..util import (
    closing_rows_by_period,
    consolidate_rows_by_period,
    join_history,
    parse_stat_start,
    resolve_unit,
    stat_field,
)

if TYPE_CHECKING:
    from ..entity import LeanUtilityMeterSensor

_LOGGER = logging.getLogger(__name__)


def _parse_rows(rows: list, source: str) -> tuple[list[dict], int]:
    """Turn recorder rows into plain dicts, dropping the incomplete ones."""
    valid: list[dict] = []
    rejected = 0
    for r in rows:
        start = parse_stat_start(stat_field(r, "start"))
        state = stat_field(r, "state")
        total = stat_field(r, "sum")
        if start is None or state is None or total is None:
            rejected += 1
            continue
        valid.append({"start": start, "state": float(state), "sum": float(total)})
    if rejected:
        _LOGGER.warning("Rejected %s incomplete statistics rows from %s", rejected, source)
    return valid, rejected


async def _async_read_rows(meter: LeanUtilityMeterSensor, statistic_id: str, end: datetime | None) -> list:
    """Read every hourly statistics row of an entity, up to `end`."""
    stats = await get_recorder_instance(meter.hass).async_add_executor_job(
        statistics_during_period,
        meter.hass,
        datetime(2000, 1, 1, tzinfo=timezone.utc),
        end,
        {statistic_id},
        "hour",
        None,
        {"sum", "state"},
    )
    return stats.get(statistic_id) or []


async def async_import_history(
    meter: LeanUtilityMeterSensor,
    source_entity: str,
    use_closing_state: bool = False,
) -> ServiceResponse:
    """Import the periods of a source entity that precede this meter's own history.

    Periods the meter already has are never replaced: the import stops before
    the first of them, and always before the running cycle.
    """
    if not source_entity:
        return {"status": "error", "message": "source_entity is required"}

    statistic_id = meter.entity_id
    source_id = "recorder"
    cycle = normalize_cycle(meter._cycle)

    if source_entity == statistic_id:
        return {"status": "error", "message": "source_entity must be another entity"}

    try:
        existing, broken = _parse_rows(
            await _async_read_rows(meter, statistic_id, None), statistic_id
        )
    except Exception as err:
        _LOGGER.error("Failed to query existing statistics for import check: %s", err)
        return {"status": "error", "message": f"Import pre-check failed: {err}"}
    if broken:
        # Their sums could not be moved along with the others.
        return {
            "status": "blocked",
            "message": f"{statistic_id} has {broken} incomplete statistics rows. Fix or clear them first.",
        }

    import_end = get_period_start(dt_util.utcnow(), cycle)
    if existing:
        import_end = min(import_end, get_period_start(min(r["start"] for r in existing), cycle))

    _LOGGER.info("Starting history import from %s to %s (periods before %s)", source_entity, statistic_id, import_end)

    try:
        rows = await _async_read_rows(meter, source_entity, import_end)
    except Exception as err:
        _LOGGER.error("Failed to retrieve statistics from source %s: %s", source_entity, err)
        return {"status": "error", "message": f"Failed to read source statistics: {err}"}

    valid_rows, rejected_rows = _parse_rows(rows, source_entity)
    valid_rows = [r for r in valid_rows if r["start"] < import_end]
    if not valid_rows:
        _LOGGER.warning("No statistics to import from %s before %s", source_entity, import_end)
        return {"status": "no_data", "imported_points": 0, "rejected_rows": rejected_rows}

    consolidate = closing_rows_by_period if use_closing_state else consolidate_rows_by_period
    imported = consolidate(valid_rows, cycle)

    statistics_data = [
        StatisticData(start=r["start"], state=r["state"], sum=r["sum"])
        for r in join_history(imported, existing)
    ]

    unit = resolve_unit(meter)

    # Leave unit_class empty to allow HA to handle it or user to customize via YAML
    unit_class = None

    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        unit_class=unit_class,
        name=meter.name or meter.entity_id,
        source=source_id,
        statistic_id=statistic_id,
        unit_of_measurement=unit,
    )

    try:
        async_import_statistics(meter.hass, metadata, statistics_data)
        _LOGGER.info(
            "Successfully imported %s consolidated points from %s into %s (rejected %s corrupted rows)",
            len(imported),
            source_entity,
            statistic_id,
            rejected_rows
        )
        return {
            "status": "success",
            "imported_points": len(imported),
            "existing_points": len(existing),
            "first_period": imported[0]["start"].isoformat(),
            "last_period": imported[-1]["start"].isoformat(),
            "rejected_rows": rejected_rows,
            "source_entity": source_entity,
            "target_entity": statistic_id,
        }
    except Exception as err:
        _LOGGER.error("Failed to inject statistics for legacy import: %s", err)
        return {"status": "error", "message": f"Failed to inject statistics: {err}"}
