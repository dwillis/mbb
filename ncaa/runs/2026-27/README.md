# Division I collection: 2026–27

Collected November 27, 2026 (America/New_York). All counts describe this snapshot, not future games or a guarantee that a provider lists every exhibition.

| Coverage | Result |
| --- | ---: |
| Division I institutions | 365 |
| Confirmed men's basketball roster URLs | 365 |
| Teams with roster data | 365 |
| Roster entries | 5,577 |
| Teams with completed-game data | 365 |
| Unique completed games with player box scores | 1,491 |
| Games with play-by-play | 1,485 |
| Final collection failures | 0 |

Membership comes from ESPN's season-specific men's basketball Division I conference listing. NCAA's statistics directory returned HTTP 403, including a retry through the final CLI. ESPN's flat team listing and conference-group listing independently returned the same 365 provider IDs. These are mapped to 365 distinct NCAA institution IDs; provider IDs never replace institution IDs. The Citadel and VMI were added because the original WBB seed omitted those men's programs. Current membership excludes stale WBB candidates and includes new Division I entrants. Membership and conference sources are retained in `../../teams/teams.json`.

364 roster URLs were verified through direct HTTP retrieval. Harvard's official roster page was confirmed through the web retrieval tool, which returned its 2026–27 men's roster; local HTTP clients and the installed browser received an Incapsula challenge page. That difference is recorded in `sources/harvard_verification.json`, in the directory's verification metadata, and in the coverage CSV.

360 roster exports primarily use athletics pages. Five use ESPN because of access or parsing limitations: Bradley, George Mason, Harvard, Utah State, and Western Illinois. Missing fields for 19 athletics rosters were supplemented from ESPN by exact normalized player name; existing athletics values were retained. Every team's report records its primary source and field supplements. Mercer and Louisiana's ESPN roster endpoints returned 404, so their athletics rosters supply the data.

WMT list, card, and table parsing uses the displayed season fields rather than global Nuxt athlete records. The national comparison caught stale or missing jersey numbers in those global records. Coaching rows are excluded. Source disagreements that remain are retained in `roster_source_comparison.json`; athletics values take precedence. All comparable teams exceeded the audit's 80% player-name overlap threshold with ESPN. The CSV and SQLite database agree on 365 teams and 5,577 entries for this season.

Game discovery used ESPN schedules for each of the 365 teams. The archive saves each completed event once, even when both participants are Division I teams. There are 2,664 team-to-game references to 1,491 files. Every file passed checks for men's league identity, season, final status, exact participants, and player box scores. Future or non-final events were retained in schedule snapshots and excluded from completed-game downloads. The raw games live in `games/espn/2026-27/`; this large directory is excluded from Git.

Six events have box scores but no ESPN play-by-play:

- Livingstone at Austin Peay — `401917950`
- Memphis at Vanderbilt — `401918987`
- Virginia Tech at Iowa — `401920378`
- Warren Wilson at North Carolina A&T — `401921153`
- Ohio at New Mexico State — `401928791`
- Fresno State at South Alabama — `401929181`

Raw ESPN summaries retain the provider's schema; they differ from Sidearm and WMT JSON. Sidearm/WMT athletics adapters are now the default; reproduce this ESPN archive with `--source espn`. A two-team CLI repeat run reused all existing ESPN event files successfully. The final code passed 29 offline tests, including wrong-sport/season rejection, membership mapping, fallback provenance, coaching-row exclusion, event deduplication, and read-only database queries.

## Files

- `coverage.csv`: one row per team, with verification method, roster source/count, game coverage, and upcoming events.
- `summary.json`: machine-readable audit totals.
- `verification.report.json`: URL verification results.
- `rosters.report.json`: final roster sources and field supplements.
- `espn_games.report.json`: team-to-game manifest, including paths and missing play-by-play counts.
- `roster_source_comparison.json`: retained differences between athletics and ESPN rosters.
- `sources/`: membership listings, raw roster and schedule snapshots, and verification evidence.
- `../../rosters/rosters_2026-27.csv`: final roster export.
- `../../rosters/rosters.db`: local SQLite database, including the earlier 2025–26 pilot.

The separate `espn_rosters.report.json` describes the initial ESPN-only source pass; its two unavailable roster endpoints were resolved using athletics data in the final roster report.

## Refresh

From the repository root:

```bash
uv run mbb teams sync -s 2026-27 --division I
uv run mbb teams verify -s 2026-27 --division I --workers 8
uv run mbb scrape -s 2026-27 --division I --db --workers 8
uv run mbb games -s 2026-27 --division I --source espn --workers 8 \
  --data-dir ncaa/runs/2026-27/games --skip-existing
```

Automated verification may report Harvard's local access problem again; roster collection still uses its validated season-specific ESPN membership and fallback. The CLI refreshes schedules and rosters; the collection scripts' source caches preserve this run for audit. `scripts/audit_national.py` rechecks the saved national files and regenerates the summary and coverage export.
