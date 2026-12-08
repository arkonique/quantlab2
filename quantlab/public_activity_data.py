"""Bounded public FDA records and repository activity with explicit source clocks."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re

from .connectors import ConnectorError, _request, _scrub, _utc

SOURCE_IDS = {'openfda', 'github'}
FDA = {
    'drug_labels': ('drug/label', 'effective_time', 'label_effective_date'),
    'drug_events': ('drug/event', 'receivedate', 'FDA_receipt_date'),
    'device_events': ('device/event', 'date_received', 'FDA_receipt_date'),
    'device_recalls': ('device/recall', 'event_date_initiated', 'recall_initiation_date'),
    'food_enforcement': ('food/enforcement', 'report_date', 'enforcement_report_date'),
    'drug_enforcement': ('drug/enforcement', 'report_date', 'enforcement_report_date'),
}
GITHUB = {'repository': '', 'commits': '/commits', 'issues': '/issues', 'pulls': '/pulls'}


def _integer(value, label, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConnectorError(f'{label} must be an integer from {minimum} to {maximum}')
    return value


def _text(value, label, maximum=500):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum or any(ord(c) < 32 for c in value):
        raise ConnectorError('Invalid ' + label)
    return value


def _instant(value, label):
    try:
        parsed = datetime.fromisoformat(_text(value, label, 64).replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        raise ConnectorError(label + ' must be a timezone-bearing ISO timestamp') from None


def _date(value):
    if value in (None, ''):
        return None
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{8}', value):
        return None
    try:
        return datetime.strptime(value, '%Y%m%d').date().isoformat()
    except ValueError:
        return None


def _fda(params, credentials):
    mode = params.get('mode')
    if mode not in FDA or set(params) - {'mode', 'search', 'limit', 'skip', 'sort'}:
        raise ConnectorError('Select a declared FDA mode with search, limit, skip and optional sort')
    path, date_field, date_meaning = FDA[mode]
    limit = _integer(params.get('limit', 10), 'limit', 1, 100)
    skip = _integer(params.get('skip', 0), 'skip', 0, 25000)
    query = {'limit': limit, 'skip': skip}
    for field in ('search', 'sort'):
        if field in params:
            query[field] = _text(params[field], field, 1000 if field == 'search' else 150)
    if credentials.get('api_key'):
        query['api_key'] = credentials['api_key']
    url = 'https://api.fda.gov/' + path + '.json'
    raw = _request(url, query, retry_429=False)
    if not isinstance(raw, dict) or not isinstance(raw.get('results'), list) or len(raw['results']) > limit:
        raise ConnectorError('FDA response is not a bounded results page')
    meta = raw.get('meta', {})
    paging = meta.get('results') if isinstance(meta, dict) else None
    if not isinstance(paging, dict) or any(type(paging.get(key)) is not int or paging[key] < 0 for key in ('skip', 'limit', 'total')):
        raise ConnectorError('FDA result pagination is missing or malformed')
    if paging['skip'] != skip or not 1 <= paging['limit'] <= limit or skip + len(raw['results']) > paging['total']:
        raise ConnectorError('FDA response pagination disagrees with the request')
    rows = []
    for original in raw['results']:
        if not isinstance(original, dict) or not original:
            raise ConnectorError('FDA result rows must be nonempty objects')
        row = dict(original)
        event = _date(original.get(date_field))
        row.update(record_type='FDA_' + mode, dataset=path, event_time=event, event_time_precision='date' if event else None,
                   source_date_field=date_field, source_date_value=original.get(date_field), source_date_meaning=date_meaning,
                   provider_record=original)
        if mode == 'drug_labels':
            for section in ('description', 'indications_and_usage', 'warnings', 'adverse_reactions', 'clinical_studies', 'boxed_warning'):
                value = original.get(section)
                if isinstance(value, list) and all(isinstance(text, str) for text in value):
                    row[section + '_text'] = '\n\n'.join(value)
        rows.append(row)
    next_skip = skip + len(rows) if rows and skip + len(rows) < paging['total'] and skip + len(rows) <= 25000 else None
    return url, query, raw, rows, {'provider_total': paging['total'], 'skip': skip, 'limit': limit,
        'returned_rows': len(rows), 'next_skip': next_skip, 'complete_result_set': skip == 0 and len(rows) == paging['total'],
        'provider_skip_ceiling': 25000}, [
        'FDA report, receipt and label-effective dates are not historical publication timestamps. Raw date fields are retained.',
        'Adverse-event reports cannot establish incidence, causality, approval or treatment effectiveness; labels are current submissions, not an as-issued label archive.']


def _github(params, credentials):
    mode = params.get('mode')
    allowed = {'mode', 'repository', 'limit', 'page'}
    if mode == 'commits':
        allowed |= {'since', 'until', 'sha'}
    if mode in {'issues', 'pulls'}:
        allowed |= {'state'}
    if mode not in GITHUB or set(params) - allowed:
        raise ConnectorError('Select a declared GitHub activity mode and its bounded filters')
    repository = _text(params.get('repository', 'microsoft/vscode'), 'repository', 200)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}', repository) or repository.split('/')[1] in {'.', '..'}:
        raise ConnectorError('repository must be an exact owner/name, without path traversal')
    limit = _integer(params.get('limit', 30), 'limit', 1, 100)
    page = _integer(params.get('page', 1), 'page', 1, 10000)
    query = {} if mode == 'repository' else {'per_page': limit, 'page': page}
    if mode == 'commits':
        for field in ('since', 'until'):
            if field in params:
                query[field] = _instant(params[field], field)
        if 'since' in query and 'until' in query and datetime.fromisoformat(query['since']) >= datetime.fromisoformat(query['until']):
            raise ConnectorError('since must precede until')
        if 'sha' in params:
            query['sha'] = _text(params['sha'], 'branch or commit', 200)
    if mode in {'issues', 'pulls'}:
        state = params.get('state', 'all')
        if state not in {'open', 'closed', 'all'}:
            raise ConnectorError('state must be open, closed or all')
        query.update(state=state, sort='created', direction='desc')
    headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    if credentials.get('api_key'):
        headers['Authorization'] = 'Bearer ' + credentials['api_key']
    url = 'https://api.github.com/repos/' + repository + GITHUB[mode]
    raw = _request(url, query, headers=headers, retry_429=False)
    originals = [raw] if mode == 'repository' else raw
    if not isinstance(originals, list) or len(originals) > (1 if mode == 'repository' else limit):
        raise ConnectorError('GitHub response is not the requested bounded page')
    rows = []
    for original in originals:
        if not isinstance(original, dict) or not original:
            raise ConnectorError('GitHub activity rows must be nonempty objects')
        row = {'record_type': 'github_' + mode, 'repository': repository, 'provider_record': original,
               'id': original.get('id'), 'url': original.get('html_url'), 'event_time': None}
        if mode == 'commits':
            commit = original.get('commit')
            if not isinstance(original.get('sha'), str) or not isinstance(commit, dict) or not isinstance(commit.get('committer'), dict):
                raise ConnectorError('GitHub commit identity or source clock is missing')
            row.update(sha=original['sha'], message=commit.get('message'),
                       event_time=_instant(commit['committer'].get('date'), 'commit time'), source_date_meaning='committer_asserted_time',
                       author_time=(commit.get('author') or {}).get('date'))
        elif mode in {'issues', 'pulls'}:
            if type(original.get('number')) is not int or not isinstance(original.get('created_at'), str):
                raise ConnectorError('GitHub issue/pull request identity or clock is missing')
            row.update(number=original['number'], title=original.get('title'), body=original.get('body'), state=original.get('state'),
                       event_time=_instant(original['created_at'], 'creation time'), updated_at=original.get('updated_at'),
                       closed_at=original.get('closed_at'), is_pull_request=mode == 'pulls' or 'pull_request' in original)
        else:
            if type(original.get('id')) is not int or not isinstance(original.get('full_name'), str):
                raise ConnectorError('GitHub repository metadata identity is missing')
            row.update(full_name=original['full_name'], description=original.get('description'),
                       stars=original.get('stargazers_count'), forks=original.get('forks_count'), open_issues=original.get('open_issues_count'),
                       updated_at=original.get('updated_at'), pushed_at=original.get('pushed_at'))
        rows.append(row)
    return url, query, raw, rows, {'page': page, 'limit': limit, 'returned_rows': len(rows),
        'next_page_candidate': page + 1 if mode != 'repository' and len(rows) == limit and page < 10000 else None,
        'has_more_verified': False, 'complete_historical_coverage': False}, [
        'Repository counters and editable text are current snapshots. Commit times are author/committer assertions, not first public observation.',
        'Issue pages can include pull requests; is_pull_request distinguishes them. Page candidates are not a verified continuation or immutable historical stream.']


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params, dict) or not isinstance(credentials, dict) or set(credentials) - {'api_key'}:
        raise ConnectorError('Unsupported public-activity source, controls or credential fields')
    url, query, raw, rows, selection, warnings = (_fda if source_id == 'openfda' else _github)(params, credentials)
    now = _utc()
    for row in rows:
        row.update(source_id=source_id, available_at=None, retrieved_at=now, known_from=now)
    return {'source_id': source_id, 'records': _scrub(rows, credentials), 'raw': _scrub(raw, credentials),
        'request': {'method': 'GET', 'url': url, 'params': _scrub(query, credentials)}, 'fetched_at': now, 'warnings': warnings,
        'provenance': {'schema_validated': True, 'validated_empty_response': not rows, 'selection': selection,
            'publication_clock': 'unknown', 'provider_product': params['mode'],
            'module_hashes': {'public_activity_data.py': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
