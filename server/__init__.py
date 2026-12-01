"""Route Time Tracking commands through existing Files sessions and business grants."""
from uuid import UUID

from webos_storage.policy import Denied, exact, parts
from webos_storage.team_projects import TEAM_FIELDS, dispatch_project


def dispatch(store, principal, request):
    app = 'time-tracking'
    operation = request.get('operation')
    if not isinstance(operation, str):
        raise Denied('Expected a Time Tracking command')
    if operation in TEAM_FIELDS:
        return dispatch_project(store, principal, request, app=app)
    if operation not in ('review-work', 'approve-work'):
        raise Denied('Unknown Time Tracking command')
    exact(request, ('resource', 'operation', 'business', 'path', 'revision'))
    business = request['business']
    revision = request['revision']
    try:
        if not isinstance(business, str) or str(UUID(business)) != business or not isinstance(revision, str):
            raise ValueError
    except ValueError as error:
        raise Denied('Expected a business ID and accepted revision') from error
    with store.tree(principal) as db:
        (receipt,) = db.execute('SELECT webos_time.review_work(%s,%s,%s,%s)',
            (business, list(parts(request['path'])), revision, operation == 'approve-work')).fetchone()
    return receipt
