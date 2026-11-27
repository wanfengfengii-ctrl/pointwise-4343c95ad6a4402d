from dataclasses import dataclass

SCHEMA = '''
CREATE TABLE IF NOT EXISTS intake_receipts (
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    receipt_id TEXT NOT NULL,
    question_id TEXT NOT NULL UNIQUE REFERENCES questions(question_id),
    sequence INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (session_id, receipt_id)
);
'''


@dataclass(frozen=True)
class IntakeReceipt:
    session_id: str
    receipt_id: str
    question_id: str
    sequence: int
    text: str


def find_intake_receipt(db, session_id, receipt_id):
    row = db.execute('SELECT * FROM intake_receipts WHERE session_id = ? AND receipt_id = ?',
                     (session_id, receipt_id)).fetchone()
    return IntakeReceipt(**dict(row)) if row is not None else None


def save_intake_receipt(db, receipt):
    db.execute('INSERT INTO intake_receipts VALUES (?, ?, ?, ?, ?)',
               (receipt.session_id, receipt.receipt_id, receipt.question_id, receipt.sequence, receipt.text))
