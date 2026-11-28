"""Use the proven WBB parsers with explicit MBB directory configuration."""
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from mbb.models import Player
from mbb.parsing import FieldExtractors
from mbb.config import TeamConfig, URLBuilder
from mbb.scrapers import ScraperFactory
from mbb.teams import page_matches


def fetch(team, season, use_playwright=False):
    cfg = TeamConfig.get_config(team['ncaa_id'])
    url = team.get('roster_url') or URLBuilder.build_url(team['url'], season, cfg['url_format'])
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    if not page_matches(response.text, season, url=response.url):
        raise ValueError('Page does not confirm men’s basketball roster and requested season')
    if cfg['type'] == 'javascript':
        scraper = ScraperFactory.create_scraper('javascript', use_playwright=use_playwright)
        return scraper.scrape_roster(team, season, cfg.get('selector','nuxt_roster'), cfg['url_format'], team['url'])
    return parse_snapshot(response.text, dict(team,roster_url=response.url), season)


def parse_wmt_list(html, team, season, url):
    """Read season-specific rendered fields rather than stale global Nuxt player records."""
    players = []
    for card in BeautifulSoup(html, 'html.parser').select('.player-list-item'):
        name = card.select_one('.player-list-item__title-link')
        if not name:
            continue
        fields = {}
        for field in card.select('.profile-field-content'):
            label = field.select_one('.profile-field-content__title')
            value = field.select_one('.profile-field-content__value')
            if label and value:
                fields[label.get_text(strip=True)] = value.get_text(' ', strip=True)
        def text(selector):
            node = card.select_one(selector)
            return node.get_text(' ', strip=True) if node else ''
        position = text('.player-list-item__position')
        height = fields.get('Height', '').replace('′', "'").replace('″', '"')
        players.append(Player(team_id=team['ncaa_id'], team=team['team'],
            name=name.get_text(' ', strip=True), jersey=text('.player-list-item__jersey-number'),
            position={'Guard':'G', 'Forward':'F', 'Center':'C'}.get(position, position),
            year=FieldExtractors.normalize_academic_year(fields.get('Class', '')),
            height=height, hometown=fields.get('Hometown', ''), high_school=fields.get('High School', ''),
            previous_school=fields.get('Previous School', ''), season=season,
            url=urljoin(url, name['href'])))
    return players


def parse_snapshot(html, team, season):
    """Parse a previously verified page without re-downloading it."""
    if not page_matches(html, season, url=team.get('roster_url',team['url'])):
        raise ValueError('Cached roster does not confirm the requested sport and season')
    rendered = parse_rendered_wmt(BeautifulSoup(html, 'html.parser'), team, season)
    if rendered:
        return rendered
    cfg = TeamConfig.get_config(team['ncaa_id'])
    if cfg['type']=='wmt_list':
        return parse_wmt_list(html,team,season,team.get('roster_url',team['url']))
    scraper = ScraperFactory.create_scraper(cfg['type'])
    response = requests.Response()
    response.status_code=200
    response._content=html.encode('utf-8')
    response.encoding='utf-8'
    response.url=team.get('roster_url',team['url'])
    # Each scraper owns its session; this does not patch global networking.
    scraper.session.get=lambda *args, **kwargs: response
    if cfg['type']=='javascript':
        raise ValueError('JavaScript-only roster requires browser rendering')
    rows=scraper.scrape_roster(team,season,cfg['url_format'])
    return list({(p.name,p.jersey):p for p in rows if p.name}.values())


def parse_rendered_wmt(soup, team, season):
    """Prefer rendered season fields to the global Nuxt athlete record."""
    result = []
    nodes = soup.select('tr:has(.roster-table-cell--full-name)')
    if not nodes:
        nodes = soup.select('.roster-list-item, .roster-card-item')
    for card in nodes:
        link = card.select_one('.roster-table-cell--full-name a[href*="/roster/player/"], a[class*=title][href*="/roster/player/"]')
        if not link:
            continue
        def text(selector):
            n = card.select_one(selector)
            return n.get_text(' ',strip=True) if n else ''
        fields = {}
        for label in card.select('[class*=profile-field] [class$="__label"], [class*=profile-field] [class$="__title"]'):
            value = label.parent.select_one('[class*=__value]')
            if value:
                fields[label.get_text(' ',strip=True).lower()] = value.get_text(' ',strip=True)
        for label,suffix in [('height','height'),('class','class-level'),('hometown','hometown'),('high school','high-school'),('previous school','previous-school')]:
            value = text(f'.roster-player-list-profile-field--{suffix}')
            if value: fields[label]=value
        basic = [v.get_text(' ',strip=True) for v in card.select('.roster-player-card-profile-field__value--basic')]
        if basic:
            fields.setdefault('height',basic[0])
            if len(basic)>2:fields.setdefault('class',basic[2])
        groups=card.select('.roster-players-list-item__profile-fields')
        if groups:
            basic=[v.get_text(' ',strip=True) for v in groups[0].select('.roster-players-list-item__profile-field')]
            if basic:fields.setdefault('height',basic[0])
            if len(basic)>2:fields.setdefault('class',basic[2])
            if len(groups)>1:
                for label,value in zip(['hometown','high school','previous school'],groups[1].select('.roster-players-list-item__profile-field')):
                    fields.setdefault(label,value.get_text(' ',strip=True))
        mapping={'height':'height-text','class':'class-level-name','hometown':'hometown','high school':'high-school','previous school':'previous-school'}
        for label,suffix in mapping.items():
            value=text(f'.roster-table-cell--{suffix}')
            if value:fields[label]=value
        jersey=text('.roster-table-cell--jersey-number-label, .roster-list-item__jersey-number, .roster-list-item__number, .rosters-list-item__number, .roster-card-item__jersey-number, .roster-card-item__number')
        if not jersey:
            # Some table layouts call this field jersey-number rather than jersey-number-label.
            jersey=text('.roster-table-cell--jersey-number')
        wsu_groups=card.select('.roster-list-item__fields-item')
        wsu_position=''
        if len(wsu_groups)>=2:
            wsu_position=wsu_groups[0].strong.get_text(' ',strip=True) if wsu_groups[0].strong else ''
            spans=wsu_groups[0].find_all('span',recursive=False)
            if spans:fields['height']=spans[0].get_text(' ',strip=True)
            if wsu_groups[1].strong:fields['class']=wsu_groups[1].strong.get_text(' ',strip=True)
            for label,value in zip(['hometown','high school','previous school'],wsu_groups[1].find_all('span',recursive=False)):
                fields[label]=value.get_text(' ',strip=True)
        position=wsu_position or text('.roster-table-cell--player-position-name, .roster-card-item__position, .roster-list-item__position, .roster-player-list-profile-field--position, .roster-players-list-item__position')
        height=fields.get('height','').replace('′',"'").replace('″','"')
        year=fields.get('class','')
        year={'1st':'Freshman','2nd':'Sophomore','3rd':'Junior','4th':'Senior','5th':'Fifth Year'}.get(year,year)
        result.append(Player(team_id=team['ncaa_id'],team=team['team'],season=season,
            name=link.get_text(' ',strip=True),player_id=link['href'].rstrip('/').split('/')[-1],
            jersey=jersey.lstrip('#'),position={'Guard':'G','Forward':'F','Center':'C'}.get(position,position),
            height=height,year=FieldExtractors.normalize_academic_year(year),
            hometown=fields.get('hometown',''),high_school=fields.get('high school',''),previous_school=fields.get('previous school',''),
            url=urljoin(team.get('roster_url',team['url']),link['href'])))
    return list({p.url:p for p in result}.values())
