# Official box-score correction audit — November 28, 2026

## Western Carolina at Wake Forest, November 21

Applied an explicit official-PDF correction to Western Carolina team field goals: 20-62 becomes 21-63, and 32.3% becomes 33.3%. The official final box-score PDF reports 21-63 in its total row and in its shooting-by-period panel (7-34 + 14-29). Together with 9 threes and 12 free throws, that reconciles to the final 63 points. Both original archive copies are backed up under originals/. Corrections include source URLs, field-level before/after values, and original/corrected SHA-256 hashes. Player rows remain as supplied; team/unassigned points are not assigned to an invented player.

Source: https://godeacs.com/documents/download/2026/11/21/2880325.PDF (page 1; preserved here).

Western Carolina now qualifies at 5/5 usable known DI games. Eligibility increases from 344 to 345 teams.

## Colgate at Washington, November 2

No defensible correction found. Checked current live feeds from both schools, Washington’s official HTML box score and original PDF, Colgate’s official cumulative statistics, and available official game notes. They retain a final Colgate score of 76 while 27 FG, seven threes, and 13 FT produce 74. Player rows also total 74. No shooting totals or final scores were invented; this game remains excluded and Colgate remains 4/5.

HTML source: https://gohuskies.com/sports/mens-basketball/stats/2026/colgate/boxscore/25433
PDF source: https://dxbhsrqyrr690.cloudfront.net/sidearm.nextgen.sites/washington.sidearmsports.com/stats/mbball/2026/pdf/20261120011117-UW1.pdf

## Rebuilt outputs

Rebuilt the game logs, both Maryland scorecards at the unchanged November 27 cutoff, publication snapshots, downloads, and site. Maryland retains eight included games, or seven without Alcorn State. All 108 internal site links pass; original-file hashes and corrected score arithmetic pass; coverage and synchronized Western Carolina highlights pass browser checks in both reports.

See corrections.json, summary.json, rebuild.log, checked-*.json, and the preserved official PDFs/text for evidence and reproducibility.
