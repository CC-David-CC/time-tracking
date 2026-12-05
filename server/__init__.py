"""Route Time Tracking commands through existing Files sessions and business grants."""
import base64
from datetime import date
import re
from uuid import UUID

from psycopg import Error
from psycopg.types.json import Jsonb

from webos_storage.policy import Denied, exact, parts
from webos_storage.team_projects import TEAM_CATALOG_FIELDS, TEAM_FIELDS, dispatch_project
from webos_storage.user_store import Conflict


MAX_PROJECT_BYTES = 128 * 1024 * 1024
PROJECT_FIELDS = {
    'project-list': ('after',),
    'project-open': ('project', 'expectedRevision'),
    'project-save': ('project', 'title', 'expectedRevision', 'data'),
}
PAYROLL_FIELDS = {
    'payroll-list': ('pay_list', ()),
    'payroll-book-options': ('pay_books', ('business', 'bookProject', 'bookRevision')),
    'payroll-connect': ('pay_configure', ('business', 'timeProject', 'timeRevision', 'bookProject',
                                      'bookRevision', 'book', 'accounts')),
    'payroll-options': ('pay_options', ('business', 'start', 'end')),
    'payroll-preview': ('pay_preview', ('business', 'start', 'end', 'reports', 'rates')),
    'payroll-approve': ('pay_approve', ('target', 'business', 'title', 'start', 'end', 'reports', 'rates', 'terms', 'digest')),
    'payroll-open': ('pay_open', ('run',)),
    'payroll-quote': ('pay_wage_command', ('wage',)),
    'payroll-pay': ('pay_wage_command', ('wage', 'target', 'fee', 'mandate')),
    'payroll-link-expense': ('pay_link_expense', ('wage', 'target', 'reference')),
}
PAYROLL_WRITES = {'payroll-connect', 'payroll-approve', 'payroll-pay', 'payroll-link-expense'}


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


def payroll_argument(request, field):
    value = request[field]
    if field in ('business', 'target', 'timeProject', 'bookProject', 'run', 'wage', 'mandate'):
        return None if field == 'mandate' and value is None else identifier(value)
    if field in ('timeRevision', 'bookRevision'):
        project_revision(identifier(request[field.replace('Revision', 'Project')]), value)
        return value
    if field in ('start', 'end') and isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise Denied('Choose a valid pay-period date') from None
    if field == 'reports' and isinstance(value, list) and 1 <= len(value) <= 200:
        return [UUID(identifier(report)) for report in value]
    if field == 'rates' and isinstance(value, dict) and 1 <= len(value) <= 200:
        for worker, rate in value.items():
            if not worker.startswith('user:') or not isinstance(rate, str) or not re.fullmatch(r'[1-9][0-9]{0,9}', rate) or int(rate) > 10**9:
                raise Denied('Enter a positive whole CC hourly rate for each worker')
            identifier(worker[5:])
        return Jsonb(value)
    if field == 'accounts' and isinstance(value, dict) and value.keys() == {'wages', 'payable', 'wallet', 'advance', 'fees'}:
        if all(isinstance(v, str) and 1 <= len(v) <= 160 and '\x00' not in v for v in value.values()):
            return Jsonb(value)
    if field == 'fee' and isinstance(value, str) and re.fullmatch(r'0|[1-9][0-9]{0,13}', value):
        return int(value)
    if field == 'digest' and isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value):
        return value
    limits = {'book': 160, 'title': 120, 'terms': 2000, 'reference': 200}
    if field in limits and isinstance(value, str) and 1 <= len(value.strip()) <= limits[field] and '\x00' not in value:
        return value.strip()
    raise Denied('Review the payroll form')


def payroll_request(store, principal, request, transfers):
    operation = request['operation']
    function, fields = PAYROLL_FIELDS[operation]
    exact(request, ('resource', 'operation', *fields))
    args = [payroll_argument(request, field) for field in fields]
    if operation == 'payroll-quote':
        args.extend((None, None, None, False, transfers))
    elif operation == 'payroll-pay':
        args.extend((True, transfers))
    placeholders = ','.join('%s' for _ in args)
    transaction = store.mutation if operation in PAYROLL_WRITES else store.tree
    try:
        with transaction(principal) as db:
            result, = db.execute(f'SELECT webos_time.{function}({placeholders})', args).fetchone()
    except Error as error:
        if error.sqlstate == 'WB409':
            raise Conflict(error.diag.message_primary) from None
        if error.sqlstate == 'WB422':
            raise Denied(error.diag.message_primary) from None
        raise
    return result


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


def dispatch(store, principal, request, *, transfers=False):
    app = 'time-tracking'
    operation = request.get('operation')
    if request.get('resource') != app or not isinstance(operation, str):
        raise Denied('Expected a Time Tracking command')
    if operation in PROJECT_FIELDS:
        return project_request(store, principal, request)
    if operation in PAYROLL_FIELDS:
        return payroll_request(store, principal, request, transfers)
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
