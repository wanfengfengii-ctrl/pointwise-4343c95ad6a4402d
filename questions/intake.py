from dataclasses import dataclass

from questions.receipts import IntakeReceipt, find_intake_receipt, save_intake_receipt
from questions.sessions import get_session
from wire import Fault, text

SCHEMA = '''
CREATE TABLE IF NOT EXISTS questions (
    question_id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    sequence INTEGER NOT NULL,
    text TEXT NOT NULL,
    UNIQUE (session_id, sequence)
);
'''


@dataclass(frozen=True)
class Question:
    session_id: str
    question_id: str
    sequence: int
    text: str


def get_question(db, question_id):
    row = db.execute('SELECT * FROM questions WHERE question_id = ?', (question_id,)).fetchone()
    if row is None:
        raise Fault(404, 'question_not_found')
    return Question(**dict(row))


def accept_question(db, session_id, receipt_id, text_value):
    get_session(db, session_id)
    receipt_id = text(receipt_id, 'receipt_id')
    body = text(text_value, 'text')
    original = find_intake_receipt(db, session_id, receipt_id)
    if original is not None:
        if original.text != body:
            raise Fault(409, 'intake_conflict')
        return original
    sequence = db.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM questions WHERE session_id = ?',
                          (session_id,)).fetchone()[0]
    question_id = f'{session_id}/Q{sequence:03d}'
    db.execute('INSERT INTO questions VALUES (?, ?, ?, ?)', (question_id, session_id, sequence, body))
    receipt = IntakeReceipt(session_id, receipt_id, question_id, sequence, body)
    save_intake_receipt(db, receipt)
    return receipt
