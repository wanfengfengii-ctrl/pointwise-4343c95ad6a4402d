from questions.intake import Question, get_question
from questions.sessions import get_session


def list_questions(db, session_id):
    get_session(db, session_id)
    rows = db.execute('SELECT * FROM questions WHERE session_id = ? ORDER BY sequence', (session_id,))
    return [Question(**dict(row)) for row in rows]


def resolve_question_ids(db, question_ids):
    return [get_question(db, question_id) for question_id in question_ids]
