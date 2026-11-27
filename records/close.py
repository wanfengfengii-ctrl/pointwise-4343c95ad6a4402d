from desk.refile import apply_refiles
from desk.worklist import find_pending_operations
from questions.listing import list_questions
from records.by_question import build_question_index, list_unanswered
from records.feed import build_feed
from records.receipts import SessionRecord, save_session_record
from wire import Fault, Unreachable


def close_session(db, session_id, read_publications, read_refiles=None):
    questions = list_questions(db, session_id)
    pending = find_pending_operations(db, session_id)
    if pending:
        raise Fault(409, 'pending_operations', operation_ids=[row['operation_id'] for row in pending])
    try:
        answers = read_publications(session_id)
        feed = build_feed(answers)
        if read_refiles is not None:
            apply_refiles(db, session_id, read_refiles(session_id))
    except (Unreachable, TypeError, ValueError) as error:
        raise Fault(503, 'publication_unavailable') from error
    question_ids = {question.question_id for question in questions}
    index = build_question_index(feed)
    if len(index) != len(feed) or not index.keys() <= question_ids or any(entry.session_id != session_id for entry in feed):
        raise Fault(503, 'invalid_publication_scope')
    record = SessionRecord(session_id, [entry.as_entry() for entry in feed], index,
                           list_unanswered(questions, index))
    save_session_record(db, record)
    return record
