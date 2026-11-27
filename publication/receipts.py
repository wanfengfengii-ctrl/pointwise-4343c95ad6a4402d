import json
from dataclasses import dataclass

from wire import canonical

SCHEMA = '''
CREATE TABLE IF NOT EXISTS submission_receipts (
    session_id TEXT NOT NULL,
    submission_id TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'publish',
    params TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (session_id, submission_id)
);
CREATE TABLE IF NOT EXISTS assignment_receipts (
    session_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    command TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (session_id, operation_id)
);
CREATE TABLE IF NOT EXISTS refile_receipts (
    session_id TEXT NOT NULL,
    refile_id TEXT NOT NULL,
    params TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (session_id, refile_id)
);
'''


@dataclass(frozen=True)
class SubmissionReceipt:
    session_id: str
    submission_id: str
    params: str
    result: dict
    kind: str = 'publish'


def find_submission_receipt(db, session_id, submission_id):
    row = db.execute('SELECT params, result FROM submission_receipts WHERE session_id = ? AND submission_id = ?',
                     (session_id, submission_id)).fetchone()
    if row is None:
        return None
    return SubmissionReceipt(session_id, submission_id, row['params'], json.loads(row['result']))


def save_submission_receipt(db, receipt, kind='publish'):
    db.execute('INSERT INTO submission_receipts VALUES (?, ?, ?, ?, ?)',
               (receipt.session_id, receipt.submission_id, kind, receipt.params, canonical(receipt.result)))


def find_assignment_receipt(db, session_id, operation_id):
    row = db.execute('SELECT kind, command, result FROM assignment_receipts WHERE session_id = ? AND operation_id = ?',
                     (session_id, operation_id)).fetchone()
    if row is None:
        return None
    return {'kind': row['kind'], 'command': json.loads(row['command']), 'result': json.loads(row['result'])}


def save_assignment_receipt(db, kind, command, result):
    db.execute('INSERT INTO assignment_receipts VALUES (?, ?, ?, ?, ?)',
               (command['session_id'], command['operation_id'], kind, canonical(command), canonical(result)))
    return {'kind': kind, 'command': command, 'result': result}


def find_refile_receipt(db, session_id, refile_id):
    row = db.execute('SELECT params, result FROM refile_receipts WHERE session_id = ? AND refile_id = ?',
                     (session_id, refile_id)).fetchone()
    if row is None:
        return None
    return {'params': row['params'], 'result': json.loads(row['result'])}


def save_refile_receipt(db, session_id, refile_id, params, result):
    db.execute('INSERT INTO refile_receipts VALUES (?, ?, ?, ?)',
               (session_id, refile_id, params, canonical(result)))
