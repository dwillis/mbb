"""Explicitly verified team baskets; never infer an allowance from a score gap."""
from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def records():
    data=json.loads((Path(__file__).parent/'data/verified_team_baskets.json').read_text())
    seen=set()
    for record in data:
        key=(record['date'],record['team_id'],record['opponent_id'])
        if key in seen or type(record['points']) is not int or record['points']!=2 or record['actor']!='TEAM' or not record['sources']:
            raise ValueError('Invalid or duplicate verified team-basket record')
        seen.add(key)
    return data


def match(row,prefix='Team'):
    own,other=('_team_id','_opponent_id') if prefix=='Team' else ('_opponent_id','_team_id')
    for record in records():
        if (row.get('Date'),row.get(own),row.get(other))!=(record['date'],record['team_id'],record['opponent_id']):continue
        # Stop applying the allowance if a later feed changes the verified totals.
        if all(row.get(prefix+key)==value for key,value in record['expected'].items()):return record
    return None


def points(row,prefix='Team'):
    record=match(row,prefix)
    return record['points'] if record else 0
