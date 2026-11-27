from publication.drafts import answer_payload
from publication.receipts import find_assignment_receipt, save_assignment_receipt
from wire import Fault

SCHEMA = '''
CREATE TABLE IF NOT EXISTS publication_bundles (
    bundle_id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL,
    UNIQUE (bundle_id, session_id)
);
CREATE TABLE IF NOT EXISTS eligibility (
    session_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    bundle_id TEXT NOT NULL,
    responder TEXT NOT NULL,
    retired INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (session_id, question_id),
    FOREIGN KEY (bundle_id, session_id) REFERENCES publication_bundles(bundle_id, session_id)
);
'''


def bundle_session(db, bundle_id):
    row = db.execute('SELECT session_id FROM publication_bundles WHERE bundle_id = ?', (bundle_id,)).fetchone()
    if row is None:
        raise Fault(404, 'bundle_not_found')
    return row['session_id']


def _seat(db, session_id, bundle_id, question_id):
    return db.execute('''
        SELECT session_id, question_id, bundle_id, responder, retired
        FROM eligibility WHERE session_id = ? AND bundle_id = ? AND question_id = ?
    ''', (session_id, bundle_id, question_id)).fetchone()


def _previous(db, kind, command):
    previous = find_assignment_receipt(db, command['session_id'], command['operation_id'])
    if previous is not None and (previous['kind'] != kind or previous['command'] != command):
        raise Fault(409, 'operation_conflict')
    return previous


def register_bundle_assignment(db, command):
    previous = _previous(db, 'assign', command)
    if previous is not None:
        return previous
    session_id, bundle_id = command['session_id'], command['bundle_id']
    bundle = db.execute('SELECT 1 FROM publication_bundles WHERE bundle_id = ?', (bundle_id,)).fetchone()
    if bundle is not None:
        raise Fault(409, 'bundle_already_registered')
    for question_id in command['question_ids']:
        registered = db.execute('SELECT 1 FROM eligibility WHERE session_id = ? AND question_id = ?',
                                (session_id, question_id)).fetchone()
        if registered is not None:
            raise Fault(409, 'question_already_assigned', question_id=question_id)
    db.execute('INSERT INTO publication_bundles VALUES (?, ?)', (bundle_id, session_id))
    db.executemany('INSERT INTO eligibility (session_id, question_id, bundle_id, responder) VALUES (?, ?, ?, ?)',
                   [(session_id, question_id, bundle_id, command['responder'])
                    for question_id in command['question_ids']])
    return save_assignment_receipt(db, 'assign', command, {'status': 'assigned', **command})


def resolve_reassignment(db, command, find_publication):
    previous = _previous(db, 'reassign', command)
    if previous is not None:
        return previous
    session_id, bundle_id, question_id = (command[key] for key in ('session_id', 'bundle_id', 'question_id'))
    seat = _seat(db, session_id, bundle_id, question_id)
    if seat is None:
        raise Fault(404, 'assignment_not_found')
    result = {key: command[key] for key in ('session_id', 'bundle_id', 'question_id', 'operation_id')}
    if seat['retired'] == 1:
        result.update(status='retired')
        return save_assignment_receipt(db, 'reassign', command, result)
    answer = find_publication(db, session_id, question_id)
    if answer is not None:
        result.update(status='answered', responder=answer.responder, answer=answer_payload(answer))
    else:
        responder = command['new_responder']
        db.execute('UPDATE eligibility SET responder = ? WHERE session_id = ? AND question_id = ? AND bundle_id = ?',
                   (responder, session_id, question_id, bundle_id))
        result.update(status='reassigned', responder=responder)
    return save_assignment_receipt(db, 'reassign', command, result)


def classify_draft(db, session_id, bundle_id, responder, question_id, publication):
    seat = _seat(db, session_id, bundle_id, question_id)
    if seat is None:
        return 'outside_bundle'
    if publication is not None:
        return 'already_published'
    if seat['retired'] == 1 or seat['responder'] != responder:
        return 'ineligible'
    return None
