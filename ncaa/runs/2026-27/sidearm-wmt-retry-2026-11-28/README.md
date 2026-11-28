# Sidearm/WMT retry — November 28, 2026

Audited the previous report for all 365 season-specific Division I teams. Retried 603 failed game references, nine WMT entries without play-by-play, and discovery for three teams. Existing files were preserved. The Maryland scorecard retains its November 27 cutoff.

The first retry recovered 12 files and skipped the two Alcorn games already recovered. Most remaining failures were valid Sidearm responses rejected by literal team-name matching. Participant validation now uses the same normalized aliases as game logs, retaining sport and season checks. Thirty-five additional feed-specific names were verified against official responses and added to the team directory. The matching pass recovered 584 files. Updating Jacksonville State's verified canonical athletics domain recovered another eight.

Total: **604 additional raw files**, representing **164 additional distinct archived games** after deduplication. Logs increased from 2,588 to 2,958 rows, and teams with archived games increased from 349 to 364. Scorecard comparison eligibility increased from 254 to 340 teams. Maryland remains 3–5 across the same eight games; its adjusted net efficiency changes from +3.4 to +3.7 with the expanded opponent data.

Remaining limitations:

- Harvard: nine direct downloads return an access-challenge page. Opponent copies nevertheless provide all six known regular-season DI games through the cutoff.
- Oregon: game 24692 returns empty JSON content; its box-score page returns 404. The report still has all seven known regular-season DI games through the cutoff.
- Central Connecticut and Tennessee Tech: their PrestoSports pages are not supported by Sidearm/WMT discovery. Tennessee Tech has six of six known regular-season DI games from opponent copies; Central Connecticut has none of five and remains excluded from comparisons.
- Five WMT October listings have no scores, team statistics, or play-by-play. They remain recorded as unavailable rather than completed-game downloads.
- One recovered Western Carolina feed reports a 63-point total but shooting counts worth 61. The original response is preserved, the discrepancy is recorded in `source_data_issues.json`, and the existing scorecard validation excludes inconsistent box scores. No statistics were invented to reconcile the source.

Validation: 104 offline tests passed. All 604 recovered payloads passed participant, sport, and season validation; 603 reconcile shooting with the final score. The 60-column game-log format, Maryland's game selection, player reconciliation, chart split controls, keyboard operation, and mobile layout were checked.

Files:

- `previous.report.json`: original 365-team report, preserved before retrying.
- `previous.teams.json`: team directory before alias and domain corrections.
- `retry.report.json` and `summary.json`: first retry pass.
- `name-matching-pass/`: second pass after correcting name matching.
- `feed_aliases.json`: source evidence for all 35 additional aliases.
- `canonical-domain.json` and `canonical-domain.report.json`: Jacksonville State correction and recovery.
- `final.report.json`: cumulative 365-team collection report, also installed at `ncaa/games/games_2026-27.report.json`.
- `final.summary.json`: before/after archive statistics and remaining coverage gaps.
- `source_data_issues.json`: source inconsistency found during validation.

Rebuilt outputs: `ncaa/games/mbblogs27_i.csv` and `ncaa/games/scorecards/2026-27/392-maryland/`.
