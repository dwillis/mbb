# Live pilot

Verified November 27, 2026 (America/New_York). Two teams cover independent providers: Maryland uses Sidearm games and person-card rosters; Penn State uses WMT games and rendered WMT roster lists.

| Season | Maryland roster | Penn State roster | Maryland game files | Penn State game files |
| --- | ---: | ---: | ---: | ---: |
| 2025–26 | 16 | 13 | 34 | 34 |
| 2026–27 | 16 | 14 | 10 | 9 |

One additional 2026–27 Penn State game appears in discovery but WMT supplies no play-by-play. Its URL is recorded in `games_2026-27.report.json` under `unavailable_refs`. This is distinct from a network or parsing error.

All 87 downloaded files passed provider metadata checks for season and participants. Sidearm payloads also confirmed two regulation halves. Repeated discovery/download runs skipped the existing files and exited successfully. Roster CSVs are in `../rosters/`; the local SQLite database contains both seasons. Raw game files are in `games/` and excluded from Git because the archive is large. Reports and fixtures are retained.

The roster pilot caught and fixed two material differences: men's weight text appended to height in Sidearm cards, and stale jersey numbers in Penn State's hidden global player data. Penn State now uses the rendered season-specific roster fields. Small excerpts from both public pages are stored under `tests/fixtures` for offline tests.

The national directory remains a candidate list seeded from WBB school records. Only these two teams have verified men's roster pages, for both seasons. Conference and division hints are not independently verified. NCAA's official MBB team listing returned HTTP 403; `teams sync` reported the failure and left the directory intact. Defiance's candidate athletics page also returned HTTP 403 and remains unverified. Lower-division and broader national coverage have not been established.

Reproduce from the repository root:

```bash
uv run python scripts/pilot.py
```

This verifies both seasons, fetches rosters into CSV and SQLite, downloads or skips game files, and saves per-command reports. A subsequent run's game reports will show skipped rather than newly saved files. `summary.json` records the initial implementation's final on-disk audit.
