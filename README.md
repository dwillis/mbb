# MBB

NCAA men's basketball team directory, roster CSV/SQLite export, and raw game box score/play-by-play downloads. The package runs independently of WBB.

## Install

```bash
uv sync --extra test
```

Run commands from this repository. Default team and roster paths are rooted here. Roster output accepts `--out-dir` or `MBB_OUTPUT_DIR`; game output accepts `--data-dir` or `MBB_GAME_DATA_DIR` (default `../mbb-game-data`).

## GitHub Pages site

The first release includes a searchable home page, Maryland's full and without-Alcorn scorecards, a downloads catalog with CSV/JSON and ZIP bundles, and an updates/coverage page with searchable Division I eligibility. Report charts retain synchronized team highlights. All links work under a project prefix such as `/mbb/`.

The site is built from small, publication-ready report snapshots committed in `site-data/`. GitHub does not need the separate game archive or browser scraping to rebuild it. `_site/` is generated and ignored.

### Republish Maryland's scorecards

Run these steps from the repository root, in order. Use one date, `AS_OF` (for example `2026-12-16`), throughout.

1. **Refresh the national game archive.** Maryland's comparisons are only as current as the other teams' games. Skip this and teams fall below the coverage minimum and drop out of the peer sets.

   ```bash
   uv run mbb games -s 2026-27 --division I --workers 8 \
     --data-dir /Users/dwillis/code/mbb-game-data --skip-existing
   ```

   Only new games are downloaded. Read the per-team lines for `failed` counts and errors. Central Connecticut and Harvard are known to fail (PrestoSports feed and a bot challenge); see the notes under Sources and outputs.

2. **Regenerate every Maryland view with the same cutoff.**

   ```bash
   uv run mbb scorecard -s 2026-27 --team 392 --as-of AS_OF --each-game --offline
   ```

   `--each-game` rewrites the full scorecard and one `without-<date>-<opponent>` view per game, and removes stale views. Run it once per update rather than regenerating views individually. Check that the output reports a full-archive eligible count (`Eligible comparison teams: 364/365` on 2026-12-09 and 2026-12-16). A figure far lower, such as 258/365, means the archive in step 1 is behind.

3. **Snapshot and build.**

   ```bash
   uv run mbb site snapshot --season 2026-27 &&
   uv run mbb site build --season 2026-27
   ```

   `snapshot` refuses to write anything, and exits non-zero, with `Full and sensitivity cutoffs differ for Maryland` if any view has a different `as_of` than the full scorecard. Because the commands are chained, `build` then never runs and `site-data/` stays unchanged. Rerun step 2 to fix it. Preview with `python -m http.server 8000 --directory _site`.

4. **Commit and push.**

   ```bash
   git add site-data/2026-27/ &&
   git commit -m "Refresh Maryland scorecards on Pages" &&
   git push origin main
   ```

A push with changes under `site-data/` starts **Publish MBB scorecards** in GitHub Actions. A push that only changes `ncaa/games/scorecards/` skips that workflow. Running it manually deploys the snapshots already committed on `main`. To preview the local build, run `python -m http.server 8000 --directory _site` and open `http://localhost:8000`.

`snapshot` reads `ncaa/games/scorecards/<season>/**/scorecard.json` by default. `build` reads `site-data/<season>/**/scorecard.json`. Both accept `--source-dir` and `--out-dir` to override these roots. Each team needs a full scorecard; sensitivity views must share its data cutoff. Snapshot preparation replaces only the selected season. Builds replace only recognized generated output directories, so stale published pages disappear without modifying source reports.

Public URLs preserve the report's source references. Workstation paths are removed: `archive:392-maryland/2026-27/22398.json`, for example, identifies an original collected file, not a public download. Original local reports remain unchanged. A snapshot date records publication preparation, while each report's cutoff records which game dates may enter the analysis. Rebuilding or deploying does not fetch new games.

To publish:

1. Connect this project to a GitHub repository with a `main` branch. Include `mbb/`, `tests/`, `ncaa/teams/`, `pyproject.toml`, `uv.lock`, `site-data/`, this README, `.gitignore`, and `.github/workflows/pages.yml` in version control. The separate raw game archive is not required.
2. In the GitHub repository, select **Settings → Pages → Source → GitHub Actions**.
3. Push to `main` or run **Publish MBB scorecards** from the Actions tab. The workflow tests the code, builds and checks the saved release, uploads `_site/`, and deploys it to Pages. Pull requests build and check the site without deploying.

The workflow currently publishes `2026-27`. Update its season argument when advancing seasons. It uses GitHub's built-in token with deployment permissions scoped to the deploy job. See the [GitHub Pages workflow documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

## Division I: 2026–27

The directory contains **365 season-specific Division I institutions**, mapped from ESPN's men's basketball conference directory to NCAA institution IDs. NCAA's statistics site returns HTTP 403; membership synchronization falls back to ESPN. Institution IDs, ESPN team IDs, and NCAA season-team IDs are separate fields. The men-only Citadel and VMI programs are included.

```bash
uv run mbb teams sync -s 2026-27 --division I
uv run mbb list-teams -s 2026-27 --division I
uv run mbb teams verify -s 2026-27 --division I --workers 8

uv run mbb scrape -s 2026-27 --division I --db --workers 8
uv run mbb games -s 2026-27 --division I --workers 8 \
  --data-dir ncaa/runs/2026-27/games --skip-existing
```

The national data and per-team reports are already saved. See [the collection report](ncaa/runs/2026-27/README.md), [roster CSV](ncaa/rosters/rosters_2026-27.csv), and [coverage CSV](ncaa/runs/2026-27/coverage.csv).

`ncaa/teams/teams.json` is the maintained directory; `teams.csv` is generated alongside it. Membership and conference are recorded under `memberships[season]`. Roster URL verification and scraper configuration are stored under `verifications[season]`. Division filters use season membership, so former members in the WBB seed are excluded and new entrants are included. Other divisions remain unverified candidate records.

URL verification confirms the sport and season in page headings or the selected season control. Harvard's official roster URL was confirmed through web retrieval; local HTTP and browser requests receive a challenge page. That exception is recorded explicitly and its roster uses ESPN.

## Sources and outputs

Roster fetching defaults to `--source auto`. It prefers verified athletics pages, falling back to ESPN when parsing or access fails. Both providers require the requested season; ESPN also requires the mapped team identity. Missing roster fields can be supplemented from the season-validated ESPN roster by exact normalized player name; existing athletics values take precedence. A per-team JSON report records the selected source, URL, player count, supplemented fields, and any athletics error. The national roster's source report is `ncaa/runs/2026-27/rosters.report.json`.

Game fetching defaults to `--source athletics`, which discovers Sidearm/WMT games and saves JSON under `<data-dir>/<team-id>-<slug>/<season>/<game-id>.json`. `--source auto` also uses Sidearm/WMT for games.

Explicit `--source espn` game fetching uses ESPN schedules to enumerate completed games and saves each unique event once under `<data-dir>/espn/<season>/<event-id>.json`. Per-team reports reference the shared files and record completed/upcoming games, failures, and games without play-by-play. Raw summaries contain ESPN's `header`, `boxscore`, and `plays` structures. Every saved summary is checked for men's league, season, final status, participants, and player box scores. Repeat runs validate and reuse existing game files; schedules are refreshed by the CLI. The same game can appear in two team manifests but occupies one file.

Select a provider explicitly:

```bash
uv run mbb scrape -s 2026-27 -teams 392 539 --source athletics --db
uv run mbb scrape -s 2026-27 -teams 392 --source espn
uv run mbb games -s 2026-27 -teams 392 539 --skip-existing
uv run mbb games -s 2026-27 --division I --source espn --skip-existing
uv run mbb teams sync -s 2026-27 --division I --source espn
```

Default game fetching retains the WBB-style Sidearm/WMT archive layout: `<team-id>-<slug>/<season>/<game-id>.json`. Those two raw schemas differ from ESPN's. Browser fallback for athletics game discovery requires `uv run playwright install chromium`; optional shot-scraper rendering requires `uv sync --extra browser`. If a dependency update changes the required Chromium version, rerun the browser installation command. Failed browser launches are cleaned up immediately so one school cannot cause asyncio errors for subsequent schools. Modern Sidearm box-score links are discovered statically even when the legacy game table is absent. Browser timeouts are reported as discovery errors rather than successful runs with zero games. PrestoSports game feeds (including Central Connecticut and Tennessee Tech) are not supported by the Sidearm/WMT downloader; installing a browser does not add that provider support. Harvard may still block local requests independently of browser installation.

Sidearm participant validation uses the same normalized directory names and explicit aliases as game logs (for example, `Murray State` matches `Murray St.`). Source-specific abbreviations are recorded as directory aliases after verification against the school's feed; sport and season checks still apply. The November 28 retry audit and remaining gaps are recorded in `ncaa/runs/2026-27/sidearm-wmt-retry-2026-11-28/`.

Both fetch commands accept `--report PATH` and return nonzero on actual failures. Games without play-by-play retain available box scores and are reported separately; future games are listed but not downloaded. Season snapshots are observations, not a guarantee that a provider covers every exhibition or later correction. Source differences are recorded in the national QA report.

## Game logs

`logs` builds a WBB-compatible, 60-column CSV from downloaded Sidearm/WMT JSON. It runs offline and reads the default `../mbb-game-data` archive (or `MBB_GAME_DATA_DIR`), including the downloader's raw team/season folders. WBB-style archive manifests and division indexes are also supported when present.

```bash
uv run mbb logs -s 2026-27 -d I
uv run mbb logs -s 2026-27 -d I --data-dir ncaa/pilot/games
uv run mbb logs -s 2026-27 -d I --out /tmp/mbb-game-logs.csv
```

The default output is `ncaa/games/mbblogs27_i.csv`; divisions II and III use `_ii` and `_iii`. Options match WBB: `-s/--season`, `-d/--division`, `-output/--out`, `--out-dir`, `--data-dir`, `--verbose`, and `--quiet`. MBB also accepts `--teams-file` to override team metadata. Archive `data/teams.json` is preferred when present; otherwise the repository directory supplies season-specific division and conference membership.

Each row contains one team's result and its opponent's box-score totals, ordered by team name and date. Shared games are deduplicated across team folders. Shooting percentages are fractions rounded to three decimals, and two-point/effective-field-goal values are calculated from makes and attempts. Overtime starts after two regulation halves. The `TeamSRS`, `TeamSOS`, `OpponentSRS`, and `OpponentSOS` columns remain `NA`, matching WBB's archive logs. `URL` identifies the local raw JSON file using a file URI.

The 60 columns are preserved. `GameType` now distinguishes `EXH`, regular games, and `UNKNOWN` when classification cannot be confirmed. `HomeAway` uses `N` for neutral sites, `@` for away, blank for home, and `?` for an unconfirmed venue. Raw WMT flags and source-backed schedule metadata supply these labels; dates and nominal home/visitor ordering are not substitutes for venue or exhibition evidence. Labels are loaded from `ncaa/games/metadata_<season>.json` and available schedule snapshots.

Logs reflect only games available in the archive; a team's rows are numbered within those available games. Unreadable, unsupported, unidentified, incomplete, and out-of-season files are reported in the summary. Missing box-score values remain empty. ESPN summary archives are not inputs to this command.

## Player shooting

`players` exports shooting totals and **share of team three-point attempts** for every qualifying player on the season's Division I teams, using the same offline Sidearm/WMT archive and regular-season DI game selection as the scorecard.

```bash
# All DI players with at least 10 three-point attempts, highest team share first.
uv run mbb players -s 2026-27 --min-3pa 10

# Reproduce the current scorecard cutoff.
uv run mbb players -s 2026-27 --as-of 2026-11-27 --min-3pa 10

# Limit comparisons to well-covered schedules and fully reconciled player threes.
uv run mbb players -s 2026-27 --min-3pa 10 --min-coverage .8 \
  --require-complete-threes --out /tmp/di-player-threes.csv

# One team's losses, or stream CSV for another tool.
uv run mbb players -s 2026-27 --team Maryland --split losses --min-3pa 10
uv run mbb players -s 2026-27 --min-3pa 10 --format csv > /tmp/player-threes.csv
```

Default output is `ncaa/games/players/<season>/players.csv`, accompanied by `players.coverage.csv` and `players.report.json`. Team filters, wins/losses splits, and nondefault attempt thresholds add a filename suffix; `--out PATH` overrides it. CSV columns include `three_made`, `three_attempted`, `three_pct`, `three_attempted_share`, `three_made_share`, `three_missed_share`, and team denominators/coverage. Percentages and shares are fractions: `0.25` means 25%. The full JSON also contains the underlying two-point, turnover, and foul aggregates and records exclusions and source warnings. `--format json` writes that report to stdout; the default prints a compact summary. `--offline` is accepted, and this command always uses local files and cached metadata.

`three_attempted_share` divides the player's attempts by **all team attempts in the selected split**, including games the player missed. The inclusive attempt threshold (default 10; set `--min-3pa 0` for all known attempt counts) is applied afterward; filtering low-volume players never shrinks the team denominator. `--split all|wins|losses` uses each team's own results. `--team` accepts an exact name or NCAA institution ID and can be repeated. `--sort` supports `three_attempted_share` (default), `three_attempted`, `three_pct`, and `three_made`, descending.

Coverage is explicit rather than silently requiring the scorecard's five-game minimum. `team_coverage` describes usable games versus the team's known completed regular DI schedule before the result split. `team_three_point_complete` requires player makes and attempts to reconcile with team totals in every selected game. Missing player rows can understate a player's observed share; use `--require-complete-threes` and optionally `--min-coverage` for comparisons requiring fuller data. The coverage CSV includes every selected DI team, including those with no games or qualifying players. No opponent exclusion from a separate scorecard is inherited, and no complete official national ranking is claimed.

## Team comparison scorecards

```bash
# Maryland is the default team; ID or exact name also works.
uv run mbb scorecard -s 2026-27 --team Maryland

# Refresh schedule labels, then build from the local game archive.
uv run mbb scorecard -s 2026-27 --team 392 --refresh-metadata

# Reproduce a cutoff offline and choose the output directory.
uv run mbb scorecard -s 2026-27 --team Maryland --as-of 2026-11-27 \
  --offline --out-dir /tmp/maryland-scorecard

# Separate sensitivity scorecard without Maryland's Alcorn State matchup.
uv run mbb scorecard -s 2026-27 --team Maryland --as-of 2026-11-27 \
  --exclude-opponent "Alcorn State" --offline
```

The command works for any confirmed Division I team. Its default output directory is `ncaa/games/scorecards/<season>/<team-id>-<slug>/`:

- `report.html`: self-contained report with an offense/defense chart, comparison scorecard, game diagnostics, player breakdowns, sensitivity splits, and a searchable coverage table.
- `scorecard.csv`: team metrics versus eligible Division I peers, conference peers, and ten peers with similar fitted schedule strength and pace.
- `games.csv`: per-game efficiencies, four-factor gaps, opponent baselines, metadata sources, and shooting scenarios.
- `coverage.csv`: eligibility and known-schedule coverage for every Division I team.
- `players.csv`: player totals and weighted two- and three-point percentages for all games, losses, and wins; team shares of attempts, misses, three-point makes, turnovers, and personal fouls; turnovers/fouls per 40 minutes and sample coverage.
- `player_games.csv`: each player's minutes, shooting counts, turnovers, and personal fouls in each included game, with the raw source link.
- `player_reconciliation.csv`: player totals versus team totals by game, showing unassigned events and incomplete data.
- `lineup_stability.csv`: rotation continuity and minute-data coverage for every Division I team, with separate stability comparison eligibility.
- `lineup_games.csv`: the selected team's adjacent-game rotation continuity, largest minute-share changes, sources, and reasons for unavailable pairs.
- `shooting_teams.csv` / `shooting_comparisons.csv`: shooting distribution points, attempt counts, shooting gaps, national/conference ranks, favorable percentiles, peer means, and medians.
- `scoring_margins.csv` / `scoring_margin_summary.csv`: exact two-point, three-point, and free-throw scoring differences by game and all/wins/losses split.
- `shooting_expectations.csv` / `shooting_expectation_summary.csv`: matchup-specific other-game shooting baselines, actual/expected makes, baseline reference intervals, data coverage, and matched-sample totals.
- `scorecard.json`: all report data and methods, including model settings and exclusions.

Chart details use visible in-page tooltips: hover over points or bars, click/tap to keep details open, and press Escape or select elsewhere to dismiss. Keyboard focus also shows point details. Tooltips stay inside the viewport and follow charts during scrolling.

The **Offense and defense in context** chart has All games, Wins, and Losses toggles. Each split uses each team's own results, with fixed axes, the same full-season comparison eligibility, and game counts in hover labels. Teams with no known-venue games in the selected split are omitted. All games retains the full-season adjusted ratings. Split ratings hold full-season opponent and venue effects fixed and estimate the team's offense/defense from the selected games using the same five-game shrinkage penalty; small splits shrink more toward the archive mean. The model is not refitted on a winners-only or losers-only schedule. These outcome-conditioned splits are descriptive, not forecasts. The full report JSON includes the points under `scatter_splits`.

Search team names or aliases above the offense/defense chart to highlight multiple teams alongside the report's team, which stays red. Colored points and labels carry across All games, Wins, and Losses with fixed axes. A selected team with no usable games in the current split stays selected and is named in a message below the controls. Remove teams individually or clear all added teams. Team selections and colors stay in sync across the offense/defense and shooting charts: adding, removing, or clearing teams in either chart updates both.

**Shooting distribution** plots own 3P% against opponent 3P%, with fixed axes for national/conference views, attempt-scaled points, and a diagonal for equal accuracy. Better shooting gaps are toward the upper right. The accompanying table shows national and conference ranks, favorable national percentiles, and peer means/medians. Shooting-gap rank uses own minus opponent 3P%, with rank 1 favorable. Peer summaries exclude the target; eligibility uses the same sample/coverage rules as the scorecard. These are raw observed rates, and opponent eFG% already incorporates three-point results.

Search team names or aliases above the shooting distribution to highlight several comparison teams with colored points and labels. The report's team stays red. Selections carry between national and conference views; selected teams outside the conference remain visible as extra comparisons without changing ranks or axes. Remove an individual team with its × button or use **Clear added teams**. Both searches include teams available in either chart; selected teams without data for a chart remain selected and are identified below its controls.

**Scoring-margin breakdown** reconciles actual scoring into `2 × (FG − 3P)`, `3 × 3P`, and free throws. All/wins/losses controls update the totals and game charts. Positive components stack right, negative components left, and a black diamond marks the final margin. Turnovers and rebounds are not added again as points.

**Opponent-adjusted shooting expectations** uses each opponent's other usable DI games through the cutoff, excluding the current matchup. Opponents' offensive 3P% supplies the baseline for their shooting against the target; opponents' 3P% allowed supplies the target's shooting baseline. At least three other games and the report's minimum coverage are required, using the known schedule after removing the current matchup. Each baseline rate is multiplied by the actual attempts in that game. Summary makes and attempts include only games with available baselines, and missing baselines remain unknown. Gray Wilson 95% bands show binomial reference uncertainty in the baseline percentage, not a prediction interval for an individual game. These comparisons do not identify luck, shot quality, defensive responsibility, sustainable ability, or deserved wins. All three additions honor intentional game exclusions and are included in `shooting_analysis` in the full JSON.

The current Maryland report is [here](ncaa/games/scorecards/2026-27/392-maryland/report.html). It correctly excludes the Georgia Tech and West Virginia exhibitions and labels Tennessee, San Diego State, and Oregon as neutral-site games.

`--exclude-opponent TEAM` creates a separate sensitivity view, accepting an exact team name or NCAA institution ID and allowing repeated flags. It removes the target team's included regular-season games against those opponents from both sides of the analysis and refits the full opponent/venue model. Team/player totals, chart splits, peer comparisons, and exports are rebuilt. Unknown or unmatched exclusions are errors. The default output is a subdirectory such as `392-maryland/without-17-alcorn-state/`; the original report and raw archive remain available. The excluded games are listed prominently, coverage denominators omit those deliberate removals, and CSV/JSON coverage retains the original known-game count. Rotation continuity omits pairs touching removed games without creating new adjacencies across the gap.

Analysis uses only confirmed non-exhibition games against confirmed Division I opponents with complete, internally consistent box scores. Missing values are not replaced with zero. Games with unknown classification are excluded. The report's game numbering restarts after exclusions; logs retain their full archive numbering.

The player section defaults to losses, with a selector for all games or wins and expandable game logs for each player. It reads the same included Sidearm/WMT game files offline and uses the local season roster to expand names only when jersey and surname agree. Missing player data does not remove a game from the team analysis; player coverage and reconciliation gaps remain explicit. WMT sparse zero counts are accepted only when that metric reconciles with the team box score (explicit per-game count aliases also work). Turnovers/fouls per 40 use only rows with known counts and minutes, which Sidearm rounds. Low-minute rates are volatile, and these are not usage-adjusted measures. Personal foul counts do not identify who allowed free throws, distinguish offensive/intentional fouls, or establish defensive matchup or lineup responsibility. Team/unassigned turnovers and other reconciliation gaps are never charged to a player.

The lineup stability section measures **rotation continuity**: for each adjacent pair of known regular-season DI games, sum the smaller of each player's two minute shares, then average those overlaps equally across usable pairs. Identical minute allocations score 100%; transferring 10 of 200 player-minutes to another player scores 95%. Normalizing each game by its total player minutes makes overtime comparable. This measures within-season playing-time stability, rather than actual five-player combinations, starters, or returning minutes from last season. Higher means more stable, not necessarily more effective; score, opponent, fouls, availability, and coaching choices can all affect minutes.

Minute totals must reconcile with five times game duration, allowing half a minute per listed Sidearm player for rounding or 0.1 minute for WMT seconds. Missing/invalid minutes and duplicate jerseys make a game unusable. A player absent from a complete box score receives zero share. Jersey and name identify players across games; inconsistent feed identities can affect continuity. Missing or unusable known games break adjacency, so the calculation never jumps over them. The same cutoff and exhibition exclusions apply. Comparison teams must also meet the team scorecard rules, have at least `max(2, --min-games)` complete minute games, `max(1, --min-games - 1)` usable pairs, and `--min-coverage` coverage of adjacent known pairs. The report shows Maryland versus eligible DI, conference, and the existing similar-schedule/pace cohort, with cohort counts, a stability rank (1 = most stable), and searchable team comparisons. Unknown schedule omissions remain a limitation of the archive.

Season shooting percentages use summed makes/attempts. Estimated possessions average the two teams' `FGA - ORB + TO + 0.475 * FTA`; raw efficiency is points per 100 of those possessions. Pace accounts for overtime. Four-factor definitions follow [Ken Pomeroy's explanation](https://kenpom.com/blog/four-factors/); the possession convention follows the [ratings glossary](https://kenpom.com/blog/ratings-glossary/).

The additive adjusted-efficiency model accounts for offense, opponent defense, and home/away/neutral venue. Team effects shrink toward the archive mean with five game-equivalents of regularization; the shared venue coefficient has a 20-observation penalty toward zero. These exploratory archive ratings are not KenPom ratings. Early schedules, weakly observed opponents, and missing games can affect both team and venue estimates. Only games with known venues enter the model.

Ranks require at least five usable games and 80% coverage of known completed DI games by default. Change those rules with `--min-games` and `--min-coverage`. Unknown venues also make a team ineligible for ranks. Peer averages exclude the selected team and weight team season rates equally. The coverage denominator includes schedule snapshots and observed games; it cannot detect every unlisted or stale schedule game, so this is not a guarantee of full national coverage.

Opponent baselines exclude the matchup being diagnosed and require at least three other usable games plus the minimum schedule coverage. They use all other games through the cutoff, rather than only games before the matchup, and are unadjusted descriptive benchmarks. The three-point scenario substitutes a common eligible-peer shooting percentage at the observed attempts, holding everything else fixed; it is not a prediction or a measure of luck.

`--refresh-metadata` refreshes ESPN schedule labels and the selected team's official schedule; game statistics still come from the local Sidearm/WMT archive. The default is offline/cache-only. Harvard and other blocked or unsupported schedules remain explicit warnings. Use `--metadata-file PATH` for a portable sidecar override and `--teams-file PATH` for alternate team metadata. `--format json` emits the report data to stdout. Default cutoff is today's New York date, capped at the requested season's end.

## Query and export

```bash
uv run mbb export -s 2026-27
uv run mbb query 'SELECT team, count(*) FROM rosters WHERE season="2026-27" GROUP BY team'
```

SQLite is opt-in with `--db`; reads use a read-only connection. Repeated roster imports replace each successfully fetched team's season rows, leaving other teams/seasons intact.

## Development and collection evidence

```bash
uv run pytest

# Optional real-browser regression checks (requires installed Playwright Chromium).
MBB_BROWSER_TESTS=1 uv run pytest tests/test_chart_tooltips_browser.py
```

`scripts/division1.py verify` checkpoints national URL verification. `scripts/espn_national.py` creates resumable source snapshots and game manifests. `scripts/parse_national_rosters.py` builds the national roster from verified page snapshots with ESPN fallback. These scripts preserve this collection's evidence under `ncaa/runs/2026-27`; use the CLI to refresh schedules and rosters on subsequent dates.

The initial two-team, two-season pilot is documented in `ncaa/pilot/README.md`. Implementation provenance is in `PORTING.md`.

### PrestoSports game recovery

Some athletics sites, including Central Connecticut, use PrestoSports rather than Sidearm/WMT. Recover their completed box scores explicitly with:

```bash
uv run python -m mbb.presto --team 127 --season 2026-27 --as-of 2026-11-28 \
  --schedule https://ccsubluedevils.com/sports/mbkb/2026-27/schedule \
  --report-dir ncaa/runs/2026-27/ccsu-presto-recovery
```

This waits for the official schedule in Chromium, preserves source HTML and URLs, validates final scores against shooting and period totals, and saves an explicitly labeled PrestoSports export in the common box-score schema. Existing files are preserved. Team/player box scores and available play text are retained; no missing statistics are invented. The standard logs and scorecard commands consume these exports. This is an explicit recovery command; the default game downloader remains Sidearm/WMT.

### Verified team baskets

`mbb/data/verified_team_baskets.json` records source-verified team scoring that is absent from player shooting totals. Colgate–Washington on November 2 has two points credited to TEAM at 2:07 of the second half, corroborated by the official play-by-play and ESPN. Validation permits this precise, documented difference for either team's perspective; it does not generally tolerate score discrepancies. A record applies only while its date, participants, and reported shooting/score totals match. A subsequently corrected feed receives no extra allowance.

Team points contribute to final scores and efficiencies and appear as a separate component in scoring-margin charts and downloads. They are never assigned to a player or added to field-goal makes/attempts. The 60-column game-log CSV format is preserved; internal log rows and scorecard diagnostics carry the verified-point annotation and public evidence URLs. Possessions remain estimates based on the reported attempts. Adding this support does not update existing logs, reports, snapshots, or the site; those change only when explicitly rebuilt.
