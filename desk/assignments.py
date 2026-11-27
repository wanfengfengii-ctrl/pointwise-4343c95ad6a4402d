import json
from dataclasses import dataclass

from agenda.preview import build_bundle_preview
from wire import Fault, canonical

SCHEMA = '''
CREATE TABLE IF NOT EXISTS desk_operations (
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    operation_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('assign', 'reassign')),
    params TEXT NOT NULL,
    command TEXT NOT NULL,
    result TEXT,
    PRIMARY KEY (session_id, operation_id)
);
CREATE TABLE IF NOT EXISTS assignments (
    session_id TEXT NOT NULL,
    question_id TEXT NOT NULL REFERENCES questions(question_id),
    bundle_id TEXT NOT NULL REFERENCES bundles(bundle_id),
    responder TEXT NOT NULL,
    initial_operation_id TEXT NOT NULL,
    answer TEXT,
    PRIMARY KEY (session_id, question_id),
    FOREIGN KEY (session_id, initial_operation_id) REFERENCES desk_operations(session_id, operation_id)
);
'''


@dataclass(frozen=True)
class DeskOperation:
    session_id: str
    operation_id: str
    kind: str
    params: dict
    command: dict
    result: dict | None = None

    def view(self):
        if self.result is not None:
            return self.result
        scope = {'question_id': self.command['question_id']} if self.kind == 'reassign' else {}
        return {'status': 'pending', 'session_id': self.session_id, 'operation_id': self.operation_id,
                'bundle_id': self.command['bundle_id'], **scope}


@dataclass(frozen=True)
class AssignmentIntent:
    session_id: str
    operation_id: str
    bundle_id: str
    responder: str
    question_ids: tuple[str, ...]

    def command(self):
        return {'session_id': self.session_id, 'operation_id': self.operation_id,
                'bundle_id': self.bundle_id, 'responder': self.responder,
                'question_ids': list(self.question_ids)}


def find_desk_operation(db, session_id, operation_id):
    row = db.execute('SELECT kind, params, command, result FROM desk_operations WHERE session_id = ? AND operation_id = ?',
                     (session_id, operation_id)).fetchone()
    if row is None:
        return None
    result = json.loads(row['result']) if row['result'] is not None else None
    return DeskOperation(session_id, operation_id, row['kind'], json.loads(row['params']),
                         json.loads(row['command']), result)


def save_desk_operation(db, operation):
    db.execute('INSERT INTO desk_operations VALUES (?, ?, ?, ?, ?, NULL)',
               (operation.session_id, operation.operation_id, operation.kind,
                canonical(operation.params), canonical(operation.command)))


def previous_operation(db, session_id, operation_id, kind, params):
    previous = find_desk_operation(db, session_id, operation_id)
    if previous is not None and (previous.kind != kind or previous.params != params):
        raise Fault(409, 'operation_conflict')
    return previous


def finalize_operation(db, operation, result):
    db.execute('UPDATE desk_operations SET result = ? WHERE session_id = ? AND operation_id = ? AND result IS NULL',
               (canonical(result), operation.session_id, operation.operation_id))


def begin_assignment(db, bundle_id, operation_id, responder):
    preview = build_bundle_preview(db, bundle_id)
    params = {'bundle_id': bundle_id, 'responder': responder}
    previous = previous_operation(db, preview.session_id, operation_id, 'assign', params)
    if previous is not None:
        return previous
    question_ids = tuple(member['question_id'] for member in preview.members)
    assigned = {row['question_id'] for row in list_assignments(db, preview.session_id)}
    for question_id in question_ids:
        if question_id in assigned:
            raise Fault(409, 'question_already_assigned', question_id=question_id)
    intent = AssignmentIntent(preview.session_id, operation_id, bundle_id, responder, question_ids)
    operation = DeskOperation(preview.session_id, operation_id, 'assign', params, intent.command())
    save_desk_operation(db, operation)
    db.executemany('INSERT INTO assignments VALUES (?, ?, ?, ?, ?, NULL)',
                   [(preview.session_id, question_id, bundle_id, responder, operation_id)
                    for question_id in question_ids])
    return operation


def confirm_assignment(db, operation, result):
    if result == {'status': 'assigned', **operation.command}:
        finalize_operation(db, operation, result)


def list_assignments(db, session_id):
    return db.execute('''
        SELECT a.* FROM assignments a JOIN questions q USING (question_id)
        WHERE a.session_id = ? ORDER BY q.sequence
    ''', (session_id,)).fetchall()
