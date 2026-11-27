from dataclasses import asdict, dataclass

from desk.assignments import (DeskOperation, finalize_operation, find_desk_operation,
                              previous_operation, save_desk_operation)
from questions.intake import get_question
from questions.sessions import get_session
from wire import Fault, canonical


@dataclass(frozen=True)
class ReassignmentIntent:
    session_id: str
    question_id: str
    bundle_id: str
    operation_id: str
    new_responder: str


def begin_reassignment(db, session_id, question_id, operation_id, new_responder):
    get_session(db, session_id)
    params = {'question_id': question_id, 'new_responder': new_responder}
    previous = previous_operation(db, session_id, operation_id, 'reassign', params)
    if previous is not None:
        return previous
    if get_question(db, question_id).session_id != session_id:
        raise Fault(404, 'question_not_found')
    row = db.execute('SELECT bundle_id, initial_operation_id FROM assignments WHERE session_id = ? AND question_id = ?',
                     (session_id, question_id)).fetchone()
    if row is None:
        raise Fault(404, 'assignment_not_found')
    initial = find_desk_operation(db, session_id, row['initial_operation_id'])
    if initial.result is None:
        raise Fault(409, 'assignment_pending', operation_id=initial.operation_id)
    pending = db.execute('''
        SELECT operation_id FROM desk_operations WHERE session_id = ? AND kind = 'reassign'
        AND result IS NULL AND json_extract(params, '$.question_id') = ?
    ''', (session_id, question_id)).fetchone()
    if pending is not None:
        raise Fault(409, 'reassignment_pending', operation_id=pending['operation_id'])
    intent = ReassignmentIntent(session_id, question_id, row['bundle_id'], operation_id, new_responder)
    operation = DeskOperation(session_id, operation_id, 'reassign', params, asdict(intent))
    save_desk_operation(db, operation)
    return operation


def matches_answer(answer, session_id, question_id, bundle_id):
    return (isinstance(answer, dict)
            and (answer.get('session_id'), answer.get('question_id'), answer.get('bundle_id'))
            == (session_id, question_id, bundle_id)
            and isinstance(answer.get('responder'), str) and bool(answer['responder'])
            and type(answer.get('sequence')) is int and answer['sequence'] > 0
            and isinstance(answer.get('submission_id'), str) and isinstance(answer.get('text'), str))


def settle_reassignment(db, operation, result):
    command = operation.command
    scope = ('session_id', 'question_id', 'bundle_id', 'operation_id')
    if any(result.get(key) != command[key] for key in scope):
        return
    # A refile retires the old assignment; a late old receipt only clears that operation.
    retired = db.execute('''
        SELECT 1 FROM desk_refiles WHERE session_id = ?
        AND ? IN (source_question_id, target_question_id)
    ''', (command['session_id'], command['question_id'])).fetchone()
    if retired is not None:
        finalize_operation(db, operation, result)
        return
    target = (command['session_id'], command['question_id'], command['bundle_id'])
    if result.get('status') == 'reassigned' and result.get('responder') == command['new_responder']:
        db.execute('''
            UPDATE assignments SET responder = ? WHERE session_id = ? AND question_id = ?
            AND bundle_id = ? AND answer IS NULL
        ''', (result['responder'], *target))
    elif result.get('status') == 'answered' and matches_answer(result.get('answer'), *target):
        answer = result['answer']
        if result.get('responder') != answer['responder']:
            return
        db.execute('''
            UPDATE assignments SET answer = ?, responder = ? WHERE session_id = ? AND question_id = ?
            AND bundle_id = ? AND answer IS NULL
        ''', (canonical(answer), answer['responder'], *target))
    else:
        return
    finalize_operation(db, operation, result)
