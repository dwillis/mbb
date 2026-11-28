"""Run from the repository root: uv run python scripts/pilot.py."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

p = argparse.ArgumentParser(description='Verify and fetch the Maryland/Penn State MBB pilot')
p.add_argument('--seasons', nargs='+', default=['2025-26', '2026-27'])
p.add_argument('--teams', nargs='+', default=['392', '539'])
a = p.parse_args()
report_dir = Path('ncaa/pilot')
report_dir.mkdir(parents=True, exist_ok=True)
results = []
for season in a.seasons:
    for command in ['teams', 'scrape', 'games']:
        args = [command] + (['verify'] if command == 'teams' else [])
        args += ['-s', season, '-teams', *a.teams]
        if command != 'teams':
            args += ['--report', str(report_dir / f'{command}_{season}.report.json')]
        if command == 'scrape':
            args += ['--db']
        if command == 'games':
            args += ['--data-dir', str(report_dir / 'games'), '--skip-existing']
        completed = subprocess.run([sys.executable, '-m', 'mbb', *args])
        results.append({'season': season, 'command': args, 'exit_code': completed.returncode})
        if completed.returncode and command == 'teams':
            break
(report_dir/'run.report.json').write_text(json.dumps(results, indent=2)+'\n')
raise SystemExit(1 if any(r['exit_code'] for r in results) else 0)
