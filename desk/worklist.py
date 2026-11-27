import json
from dataclasses import dataclass

from desk.assignments import list_assignments
from questions.listing import list_questions
from questions.sessions import get_session


@dataclass(frozen=True)
class WorkItem:
    question_id: str
    bundle_id: str
    text: str
    responder: str
    status: str
    pending_operation_id: str | None
    answer: dict | None
    refile_id: str | None = None


def find_pending_operations(db, session_id):
    return db.execute('''
        SELECT operation_id, kind, command FROM desk_operations WHERE session_id = ? AND result IS NULL
        ORDER BY operation_id
    ''', (session_id,)).fetchall()


def _supplement_sources(db, session_id):
    rows = db.execute('SELECT source_question_id, refile_id FROM desk_refiles WHERE session_id = ?',
                      (session_id,))
    return {row['source_question_id']: row['refile_id'] for row in rows}


def get_worklist(db, session_id, responder=None):
    get_session(db, session_id)
    originals = {question.question_id: question for question in list_questions(db, session_id)}
    pending = {}
    for row in find_pending_operations(db, session_id):
        command = json.loads(row['command'])
        scope = command['question_ids'] if row['kind'] == 'assign' else [command['question_id']]
        pending.update((question_id, row['operation_id']) for question_id in scope)
    sources = _supplement_sources(db, session_id)
    items = []
    for row in list_assignments(db, session_id):
        if responder is not None and responder != row['responder']:
            continue
        question_id = row['question_id']
        answer = json.loads(row['answer']) if row['answer'] is not None else None
        operation_id = pending.get(question_id)
        status = 'awaiting_answer'
        if answer is not None:
            status = 'answered'
        elif operation_id is not None:
            status = 'pending'
        item = WorkItem(question_id, row['bundle_id'], originals[question_id].text,
                        row['responder'], status, operation_id, answer)
        # Only the lecture question awaiting its supplement carries the refile number.
        if answer is None and question_id in sources:
            object.__setattr__(item, 'refile_id', sources[question_id])
        items.append(item)
    return items
