import json
from dataclasses import asdict, dataclass

from wire import Fault, canonical

SCHEMA = '''
CREATE TABLE IF NOT EXISTS session_records (
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(session_id),
    snapshot TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    entries: list[dict]
    by_question: dict[str, dict]
    unanswered: list[dict]

    def directory(self):
        return {'session_id': self.session_id, 'entries': self.entries, 'unanswered': self.unanswered}


def save_session_record(db, record):
    db.execute('''
        INSERT INTO session_records VALUES (?, ?)
        ON CONFLICT (session_id) DO UPDATE SET snapshot = excluded.snapshot
    ''', (record.session_id, canonical(asdict(record))))


def load_session_record(db, session_id):
    row = db.execute('SELECT snapshot FROM session_records WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise Fault(404, 'record_not_found')
    return SessionRecord(**json.loads(row['snapshot']))
