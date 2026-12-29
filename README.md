# Lean Utility Meter

[![Marketplace Custom](https://img.shields.io/badge/Marketplace-Custom-41BDF5.svg)](https://www.home-assistant.io/integrations/marketplace/)
[![Validate](https://github.com/nicola-spreafico/home-assistant-lean-utility-meter/actions/workflows/validate.yml/badge.svg)](https://github.com/nicola-spreafico/home-assistant-lean-utility-meter/actions/workflows/validate.yml)
[![GitHub Release](https://img.shields.io/github/v/release/nicola-spreafico/home-assistant-lean-utility-meter)](https://github.com/nicola-spreafico/home-assistant-lean-utility-meter/releases)
[![License: GPL-3.0](https://img.shields.io/github/license/nicola-spreafico/home-assistant-lean-utility-meter)](LICENSE)
[![GitHub Last Commit](https://img.shields.io/github/last-commit/nicola-spreafico/home-assistant-lean-utility-meter)](https://github.com/nicola-spreafico/home-assistant-lean-utility-meter/commits)
[![GitHub Issues](https://img.shields.io/github/issues/nicola-spreafico/home-assistant-lean-utility-meter)](https://github.com/nicola-spreafico/home-assistant-lean-utility-meter/issues)
[![Buy Me a Pizza](https://img.shields.io/badge/Buy%20me%20a%20pizza-%F0%9F%8D%95-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/mf3ebnouct)

<p align="center">
  <img src="custom_components/lean_utility_meter/brand/icon.png" alt="Lean Utility Meter">
</p>

**A drop-in extension of Home Assistant's `utility_meter` that keeps your counters live in the UI while storing only what matters: one consolidated point per closed cycle, instead of thousands of intermediate rows.**

## Why this integration exists

> *"Is your Home Assistant database growing by thousands of rows just because a
> utility meter stores every intermediate reading forever — when all you ever
> look back at is the value of the closed month?"*

> *"Do you want meters that stay live on your dashboards, without paying for
> them with years of hourly history you will never read?"*

Lean Utility Meter was created for these cases. It separates the two jobs a meter actually has:

- **Live visualization** — the sensor keeps growing in real time on your dashboards, exactly like a classic utility meter.
- **Consolidated persistence** — long-term history gets exactly **one point per closed cycle**, written directly into Long-Term Statistics outside the recorder pipeline.

The result: reactive dashboards in the short term, a dramatically lighter database in the long term — with full compatibility with standard `utility_meter` options (cycles, tariffs, cron, net consumption, …). Wondering why a meter should ever store thousands of rows in the first place? Start from [Concept & Motivation](docs/concept.md).

> **"How I moved from 13,246 database rows to one row per year"** — a real yearly gas meter tracked since January 2025 had accumulated 13,246 hourly rows in Long-Term Statistics; after one `thin_history` run it stores exactly one consolidated point per year (a 4,400:1 reduction), while the live counter keeps updating in real time.

## Installation

### Marketplace (Home Assistant 2026.11 or newer)

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=nicola-spreafico&repository=home-assistant-lean-utility-meter&category=integration)

The Marketplace is built into Home Assistant and replaces HACS. Use the button
above, or:

1. Open **Settings > Marketplace** and select **Add from link**.
2. Enter `nicola-spreafico/home-assistant-lean-utility-meter` and select **Add**.
   Connect your GitHub account if the Marketplace asks for it.
3. Open **Lean Utility Meter** in the list and select **Install**.
4. Restart Home Assistant if a repair asks for it.

### HACS (Home Assistant 2026.10 or older)

Use [Install Lean Utility Meter with HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=nicola-spreafico&repository=home-assistant-lean-utility-meter&category=integration), or:

1. Open HACS.
2. Add this repository as a custom repository, with the **Integration** type.
3. Install **Lean Utility Meter**.
4. Restart Home Assistant.

### Manual installation

Copy `custom_components/lean_utility_meter` into the Home Assistant
`custom_components` directory, then restart Home Assistant.

## Quick Start

```yaml
lean_utility_meter:
  monthly_electricity:
    source: sensor.energy_total
    cycle: monthly

recorder:
  exclude:
    entities:
      - sensor.monthly_electricity   # Lean manages its own LTS — recorder isn't needed
```

That's it: the meter behaves like a normal utility meter for live state and dashboards, but its stored history stays at one point per month. Because Lean deliberately does not create 5-minute short-term statistics, the standard entity detail popup may show **"No statistics found"**; use a statistics-based card to chart the consolidated history. See [Configuration](docs/configuration.md) for all options and [How It Works](docs/how-it-works.md#entity-detail-popup-no-statistics-found) for the full explanation and why the recorder exclusion is part of the design.

### Changed your mind?

The options are the core ones, so going back is a matter of changing the domain: rename `lean_utility_meter:` to `utility_meter:`, drop the recorder exclusion, and you have the native meter again — same sources, same cycles, same tariffs. Nothing in this integration has to be uninstalled for that to work.

The one thing to plan is the entity ids. Home Assistant keys the entity registry on *(domain, platform, unique id)*, so a native meter is a different registration from a Lean one even with an identical `unique_id` — recreate them side by side and the new meters come up as `sensor.…_2` while the old rows keep the original ids. Two restarts avoid that:

1. Remove the `lean_utility_meter:` block and restart. The meters stay in the registry, now unavailable.
2. Delete them (*Settings → Devices & Services → Entities*, filter by unavailable), which frees their entity ids.
3. Add the `utility_meter:` block and restart. The native meters register with the original ids.

Long-term statistics are keyed by entity id, so with the ids preserved the history carries over — but from that point it is written the native way, meaning the recorder's hourly rows rather than one consolidated point per cycle. Past cycles keep the shape Lean gave them; new ones do not.

## Highlights

- **Drop-in** — inherits standard `utility_meter` semantics: `cycle`, `cron`, `tariffs`, `delta_values`, `net_consumption`, …
- **Live but throttled** — the current cycle updates in the UI in real time; LTS writes are throttled by a configurable `live_update_interval`
- **Migration-friendly** — dedicated services to import history from an existing meter and to retro-thin noisy legacy data
- **Self-monitoring** — raises Home Assistant Repairs when the setup drifts from the recommended state
- **Crash-resilient** — on startup the meter reconciles with the recorder database: missed rollover resets are applied retroactively and stale restored values are replaced by the last 5-minute upsert, avoiding the classic "double day" after a hard crash ([details](docs/operational-notes.md#crash-and-restart-recovery))
- **Beyond utilities** — can also track non-monotonic signals (e.g. photovoltaic self-sufficiency percentage) on periodic cycles

## Documentation

| Page | What you'll find |
| --- | --- |
| [Concept & Motivation](docs/concept.md) | Why this exists: the problem, benefits with real numbers, community references |
| [How It Works](docs/how-it-works.md) | Operational model and why recorder exclusion is by design |
| [Configuration](docs/configuration.md) | All options (inherited and Lean-specific) with YAML examples |
| [Services & Actions](docs/services.md) | `thin_history`, `import_history`, `clear_history`, `calibrate`, `reset` — what each touches and when to use it |
| [Migration Workflows](docs/migration.md) | Converting an existing meter in place, or migrating in parallel with zero downtime |
| [Energy Dashboard](docs/energy-dashboard.md) | Feeding the dashboard with an hourly Lean meter: point budget, entity ids vs external statistics, the "not tracked" warning |
| [Repairs](docs/repairs.md) | The self-diagnostics the integration reports and how to react |
| [The UI surface](docs/ui.md) | The device pages: meters grouped by source, and how meters created by other integrations differ |
| [Measuring Data Weight (SQL)](docs/sql-analysis.md) | Queries to verify the real storage impact on your own database |
| [Operational Notes](docs/operational-notes.md) | Compatibility, crash/restart recovery, rollover edge cases |
| [Advanced Uses](docs/advanced-uses.md) | Tracking non-monotonic metrics beyond classic utilities |

Suggested reading path: understand the problem ([Concept](docs/concept.md)) → understand the model ([How It Works](docs/how-it-works.md)) → apply it ([Configuration](docs/configuration.md), [Migration](docs/migration.md)) → verify with numbers ([SQL](docs/sql-analysis.md)).

## Safety and Disclaimer

This integration includes actions that can delete or rewrite statistical data. Before running `thin_history`, `clear_history`, or large imports:

1. make a recent verified backup
2. test first on a non-critical entity
3. apply to production only after validation

Use at your own risk: authors are not responsible for data loss or corruption caused by misuse.
