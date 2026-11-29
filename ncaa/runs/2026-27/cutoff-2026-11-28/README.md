# Cutoff advanced to November 28, 2026

Rebuilt logs, both Maryland scorecards, publication snapshots, downloads, and site from the existing local archive. No additional game fetching was performed. Both scorecards now use 2026-11-28 rather than 2026-11-27. Maryland retains eight included games (seven without Alcorn State).

Colgate–Washington is included using the explicit two-point TEAM basket at 2:07 in the second half, corroborated by official and ESPN play-by-play. Colgate’s 27-62 field goals and all player statistics are unchanged. Team points appear separately in scoring components; unrelated inconsistent games remain subject to normal validation. UC Irvine’s November 28 Seattle game is now within the cutoff.

The rebuilt full comparison pool has 355 eligible teams. See summary.json for current coverage and Maryland ratings, before-*.json and before-coverage.csv for previous values, and rebuild.log for command output.

Validation: 154 offline regression tests passed. The actual Colgate log row passes source-scoped validation with two verified points, and its scoring components reconcile to the -14 margin. Both site reports show the new cutoff; both ZIP bundles match their JSON; Colgate and UC Irvine are eligible; synchronized Colgate selection and hover work. All 108 internal links pass. No site deployment was performed.
