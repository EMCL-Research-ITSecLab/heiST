"""Exercise-scoped research metadata and recording controls."""
import re
from flask import Blueprint, current_app, request
from psycopg2.errors import ForeignKeyViolation, InsufficientPrivilege

from .context import body, rate_limit, repository, require_admin, require_user
from .errors import ApiError
from .validation import choice, positive_id, text

blueprint = Blueprint('research', __name__)


@blueprint.get('/research/attempts')
def attempts():
    actor = require_user()
    if not current_app.config['RESEARCH_CATALOG_ENABLED']:
        raise ApiError('Research catalog unavailable', 404)
    repo = repository()
    if not repo.scalar('web_research_access', actor['id']):
        raise ApiError('Research access required', 403)
    rate_limit('research-attempts', str(actor['id']), 60)
    before = request.args.get('before')
    if before is not None:
        before = positive_id(before, 'attempt cursor')
    search = text(request.args.get('q', ''), name='Search', maximum=100).strip()
    state = choice(request.args.get('state', 'all'), ('all', 'running', 'ended'), 'attempt state')
    result = repo.call('web_research_attempts', actor['id'], before, search, state)
    items = result[:50]
    states = {item['attempt_id']: item for item in repo.call(
        'web_research_recording_states', actor['id'], [item['attempt_id'] for item in items])} if items else {}
    visible = [item for item in items if item['attempt_id'] in states]
    return {'success': True, 'data': {
        'attempts': [{**item, 'attempt_id': str(item['attempt_id']),
                      'instance_id': str(item['instance_id']), 'exercise_id': str(item['exercise_id']),
                      'recording': states[item['attempt_id']]['state'],
                      'may_delete': states[item['attempt_id']]['may_delete']}
                     for item in visible],
        'next_before': str(visible[-1]['attempt_id']) if len(result) > 50 and visible else None,
    }}


@blueprint.post('/admin/research/grants')
def grant():
    actor = require_admin()
    if not current_app.config['RESEARCH_CATALOG_ENABLED']:
        raise ApiError('Research catalog unavailable', 404)
    rate_limit('research-grants', str(actor['id']), 30)
    data = body()
    identifier = positive_id(data.get('user_id'), 'user identifier')
    exercise = positive_id(data.get('exercise_id'), 'exercise identifier')
    permission = choice(data.get('permission'), ('viewer', 'training_operator', 'delete_recording'),
                        'research permission')
    enabled = data.get('enabled')
    if type(enabled) is not bool:
        raise ApiError('Choose whether to grant or revoke access')
    try:
        changed = repository().scalar('web_manage_research_grant', actor['id'], identifier,
                                      exercise, permission, enabled)
    except ForeignKeyViolation:
        raise ApiError('User or exercise not found', 404) from None
    except InsufficientPrivilege:
        raise ApiError('Administrator access required', 403) from None
    return {'success': True, 'data': {'changed': changed}}


def _retention_days(data):
    if 'days' not in data:
        raise ApiError('Set a retention period or keep recordings indefinitely')
    days = data['days']
    if days is not None and (type(days) is not int or not 1 <= days <= 36500):
        raise ApiError('Retention must be indefinite or 1–36500 days')
    return days


@blueprint.route('/admin/research/retention', methods=['GET', 'PUT'])
def retention():
    actor = require_admin()
    if not current_app.config['RESEARCH_CATALOG_ENABLED']:
        raise ApiError('Research catalog unavailable', 404)
    repo = repository()
    if request.method == 'PUT':
        rate_limit('research-retention', str(actor['id']), 20)
        data = body()
        days = _retention_days(data)
        fingerprint = data.get('fingerprint')
        if not isinstance(fingerprint, str) or not re.fullmatch('[a-f0-9]{64}', fingerprint):
            raise ApiError('Preview the retention change before applying it')
        if not repo.scalar('web_apply_research_retention', actor['id'], days, fingerprint):
            raise ApiError('The retention preview has changed. Preview the change again.', 409)
    result = repo.call('web_research_retention', actor['id'], one=True)
    if result is None:
        raise ApiError('Administrator access required', 403)
    return {'success': True, 'data': result}


@blueprint.post('/admin/research/retention/preview')
def preview_retention():
    actor = require_admin()
    if not current_app.config['RESEARCH_CATALOG_ENABLED']:
        raise ApiError('Research catalog unavailable', 404)
    rate_limit('research-retention-preview', str(actor['id']), 30)
    days = _retention_days(body())
    result = repository().call('web_research_retention_preview', actor['id'], days, one=True)
    if result is None:
        raise ApiError('Administrator access required', 403)
    return {'success': True, 'data': {**result, 'sample': [str(item) for item in result['sample']]}}


@blueprint.get('/research/attempts/<identifier>/recording')
def recording_overview(identifier):
    actor = require_user()
    if not current_app.config['RESEARCH_CATALOG_ENABLED']:
        raise ApiError('Research catalog unavailable', 404)
    attempt = positive_id(identifier, 'attempt identifier')
    rate_limit('research-overview', str(actor['id']), 60)
    overview = repository().call('web_research_recording_overview', actor['id'], attempt, one=True)
    if overview is None:
        raise ApiError('Research attempt not found', 404)
    available = bool(current_app.config['RESEARCH_EXPORT_SSH_CONFIG']) and repository().scalar(
        'research_export_authorized', actor['id'], attempt) is True
    return {'success': True, 'data': {**overview, 'may_export': available}}


@blueprint.get('/research/attempts/<identifier>/export')
def export_recording(identifier):
    actor = require_user()
    config = current_app.config['RESEARCH_EXPORT_SSH_CONFIG']
    if (not current_app.config['RESEARCH_CATALOG_ENABLED'] or not config
            or request.method != 'GET'):
        raise ApiError('Research export unavailable', 404)
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        raise ApiError('Request origin is not permitted', 403)
    attempt = positive_id(identifier, 'attempt identifier')
    rate_limit('research-export', str(actor['id']), 5)
    if repository().scalar('research_export_authorized', actor['id'], attempt) is not True:
        raise ApiError('Research export unavailable', 404)
    from .research_download import download
    return download(config, actor['id'], attempt)


@blueprint.delete('/research/attempts/<identifier>/recording')
def remove_recording(identifier):
    actor = require_user()
    if not current_app.config['RESEARCH_CATALOG_ENABLED']:
        raise ApiError('Research catalog unavailable', 404)
    attempt = positive_id(identifier, 'attempt identifier')
    if str(attempt) != body().get('confirm_attempt'):
        raise ApiError('Confirm the attempt identifier')
    rate_limit('research-delete', str(actor['id']), 20)
    state = repository().scalar('web_request_research_deletion', actor['id'], attempt)
    if state is None:
        raise ApiError('Recording not found or deletion is unavailable', 404)
    return {'success': True, 'data': {'state': state}}, 202 if state == 'pending' else 200
