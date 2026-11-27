from desk.assignments import confirm_assignment, find_desk_operation
from desk.reassignment import matches_answer, settle_reassignment
from wire import canonical


def apply_publication_results(db, session_id, answers):
    for answer in answers:
        if not isinstance(answer, dict):
            continue
        question_id = answer.get('question_id')
        bundle_id = answer.get('bundle_id')
        if not isinstance(question_id, str) or not isinstance(bundle_id, str):
            continue
        if matches_answer(answer, session_id, question_id, bundle_id):
            # The answer's bundle records where it was actually issued; the work order
            # keeps the question's own original bundle, so match on session and question.
            db.execute('''
                UPDATE assignments SET answer = ?, responder = ? WHERE session_id = ?
                AND question_id = ? AND answer IS NULL
            ''', (canonical(answer), answer['responder'], session_id, question_id))


def reconcile_operation(db, operation, envelope):
    current = find_desk_operation(db, operation.session_id, operation.operation_id)
    if current.result is not None or not isinstance(envelope, dict):
        return current
    if envelope.get('kind') != current.kind or envelope.get('command') != current.command:
        return current
    result = envelope.get('result')
    if not isinstance(result, dict):
        return current
    if current.kind == 'assign':
        confirm_assignment(db, current, result)
    else:
        settle_reassignment(db, current, result)
    return find_desk_operation(db, current.session_id, current.operation_id)
