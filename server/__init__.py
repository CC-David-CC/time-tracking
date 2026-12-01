"""Route Time Tracking commands through existing Files sessions and business grants."""
import base64
import re
from uuid import UUID

from webos_storage.policy import Denied, exact, parts
from webos_storage.team_projects import TEAM_CATALOG_FIELDS, TEAM_FIELDS, dispatch_project


MAX_PROJECT_BYTES = 128 * 1024 * 1024
PROJECT_FIELDS = {
    'project-list': ('after',),
    'project-open': ('project', 'expectedRevision'),
    'project-save': ('project', 'title', 'expectedRevision', 'data'),
}


def identifier(value):
    try:
        if isinstance(value, str) and str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise Denied('Expected an immutable project or business ID')


def project_revision(project, value):
    if not isinstance(value, str) or not re.fullmatch(re.escape(project) + r'\.[1-9][0-9]{0,18}', value):
        raise Denied('Expected the accepted project revision')


def receipt(row):
    item, title, revision, digest, size = row[:5]
    return {'id':str(item), 'title':title, 'acceptedRevision':revision, 'sha256':digest, 'bytes':size}


def project_request(store, principal, request):
    operation = request['operation']
    exact(request, ('resource', 'operation', *PROJECT_FIELDS[operation]))
    if operation == 'project-list':
        after = request['after']
        with store.tree(principal) as db:
            rows = db.execute('SELECT * FROM webos_time.list_projects(%s)',
                              (None if after is None else identifier(after),)).fetchall()
        return {'projects':[receipt(row) for row in rows[:64]], 'next':str(rows[63][0]) if len(rows)>64 else None}
    project = identifier(request['project'])
    expected = request['expectedRevision']
    if expected is not None:
        project_revision(project, expected)
    if operation == 'project-open':
        with store.tree(principal) as db:
            row = db.execute('SELECT * FROM webos_time.open_project(%s,%s)', (project,expected)).fetchone()
        return {**receipt(row), 'data':base64.b64encode(row[5]).decode('ascii')}

    title, encoded = request['title'], request['data']
    if not isinstance(title,str) or title != title.strip() or not 1 <= len(title) <= 120:
        raise Denied('Expected a timesheet name')
    if not isinstance(encoded,str) or not 0 < len(encoded) <= 4*((MAX_PROJECT_BYTES+2)//3):
        raise Denied('Expected a bounded timesheet')
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise Denied('Invalid timesheet encoding') from None
    with store.mutation(principal) as db:
        row = db.execute('SELECT * FROM webos_time.save_project(%s,%s,%s,%s)',(project,title,expected,data)).fetchone()
    return receipt(row)


def dispatch(store, principal, request):
    app = 'time-tracking'
    operation = request.get('operation')
    if request.get('resource') != app or not isinstance(operation, str):
        raise Denied('Expected a Time Tracking command')
    if operation in PROJECT_FIELDS:
        return project_request(store, principal, request)
    if operation in TEAM_FIELDS or operation in TEAM_CATALOG_FIELDS:
        return dispatch_project(store, principal, request, app=app, catalog_projects=True)
    if operation not in ('review-work', 'approve-work'):
        raise Denied('Unknown Time Tracking command')
    catalog = 'project' in request
    selector = 'project' if catalog else 'path'
    exact(request, ('resource', 'operation', 'business', selector, 'revision'))
    business = identifier(request['business'])
    revision = request['revision']
    if catalog:
        target = identifier(request['project'])
        project_revision(target, revision)
    else:
        target = list(parts(request['path']))
        if not isinstance(revision, str):
            raise Denied('Expected an accepted revision')
    query = ('SELECT webos_time.review_catalog_work(%s,%s,%s,%s)' if catalog else
             'SELECT webos_time.review_work(%s,%s,%s,%s)')
    with store.tree(principal) as db:
        (result,) = db.execute(query, (business, target, revision, operation == 'approve-work')).fetchone()
    return result
