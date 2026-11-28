"""MBB configuration. School overrides are populated from the selected directory."""
import os
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parents[1]
TEAMS_FILE = REPO_ROOT / 'ncaa/teams/teams.json'
OUTPUT_DIR = REPO_ROOT / 'ncaa/rosters'
DB_PATH = OUTPUT_DIR / 'rosters.db'
GAMES_DIR = REPO_ROOT / 'ncaa/games'

def resolve_output_dir(out_dir=None):
    return Path(out_dir or os.environ.get('MBB_OUTPUT_DIR') or OUTPUT_DIR)

class URLBuilder:
    @staticmethod
    def build_url(base_url, season, url_format='default', entity_type='player'):
        base = base_url.rstrip('/')
        path = 'coaches' if entity_type == 'coach' else 'roster'
        formats = {
            'default': f'{base}/{path}/{season}',
            'query_season': f'{base}/{path}/?season={season}',
            'season_path': f'{base}/{path}/season/{season}',
            'season_first': f'{base}/{season}/{path}',
            'four_digit_year': f'{base}/{path}/{season[:4]}-{season[:2]}{season[-2:]}',
            'year_only': f'{base}/{path}/{season[:4]}',
        }
        if url_format not in formats:
            raise ValueError(f'Unsupported URL format: {url_format}')
        return formats[url_format]

class TeamConfig:
    VUE_DATA_TEAMS = {}
    PRESTOSPORTS_SEASON_FIRST = {}
    ADD_STATE_TO_HOMETOWN = set()

    @classmethod
    def configure(cls, teams):
        cls.VUE_DATA_TEAMS = {int(t['ncaa_id']): t.get('scraper', {}) for t in teams}

    @classmethod
    def get_config(cls, team_id):
        return {'type': 'standard', 'url_format': 'default', **cls.VUE_DATA_TEAMS.get(int(team_id), {})}

ENTITY_CONFIGS = {
    'player': {
        'sidearm_selectors': [
            '.sidearm-roster-player',
            '.sidearm-roster-list-item',
            '.s-person-card',  # Used by some teams
            '.player-card'  # PrestoSports card layout
        ],
        'sidearm_container': '.sidearm-roster-players',
        'field_selectors': {
            'name': ['.sidearm-roster-player-name', 'h3 a', '.sidearm-roster-player-name-link', '.name'],  # .name for PrestoSports
            'jersey': ['.sidearm-roster-player-jersey-number', '.sidearm-roster-player-jersey'],
            'position': ['.sidearm-roster-player-position', '.position'],  # .position for PrestoSports
            'height': ['.sidearm-roster-player-height', '.height'],  # .height for PrestoSports
            'academic_year': ['.sidearm-roster-player-academic-year', '.sidearm-roster-player-academic-year-long', '.year'],  # .year for PrestoSports
            'hometown': ['.sidearm-roster-player-hometown', '.hometown'],  # .hometown for PrestoSports
            'high_school': ['.sidearm-roster-player-highschool', '.sidearm-roster-player-high-school', '.high-school']  # .high-school for PrestoSports
        },
        'output_fields': ['team', 'team_id', 'season', 'jersey', 'name', 'position', 
                         'height', 'academic_year', 'hometown', 'high_school', 'previous_school', 'url'],
        'csv_prefix': 'rosters',
        'entity_label': 'players'
    },
    'coach': {
        'sidearm_selectors': [
            '.sidearm-roster-coach',
            '.sidearm-roster-coaches-card',
            '.sidearm-roster-staff-item',  # Wyoming uses this structure
            '.s-person-card--list',  # Newer Sidearm design (e.g., Baylor)
            '.s-person-card'  # Some sites reuse player cards for staff listings
        ],
        'sidearm_container': '.sidearm-roster-coaches',
        'field_selectors': {
            'name': ['.sidearm-roster-coach-name', '.sidearm-roster-staff-name', '.s-person-details__personal-single-line', 'h3', 'h4', 'strong a', 'a'],
            'title': ['.sidearm-roster-coach-title', '.sidearm-roster-staff-title', '.sidearm-roster-coach-position', '.s-person-details__position', '.title'],
            'experience': ['.sidearm-roster-coach-seasons', '.sidearm-roster-coach-experience'],
            'alma_mater': ['.sidearm-roster-coach-college', '.sidearm-roster-coach-alma-mater']
        },
        'output_fields': ['team_id', 'team', 'name', 'title', 'url', 'season'],
        'csv_prefix': 'coaches',
        'entity_label': 'coaches'
    }
}


