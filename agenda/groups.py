from dataclasses import dataclass

from agenda.membership import save_members, validate_members
from agenda.topics import resolve_topic
from questions.sessions import get_session
from wire import Fault

SCHEMA = '''
CREATE TABLE IF NOT EXISTS bundles (
    number INTEGER PRIMARY KEY,
    bundle_id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    FOREIGN KEY (session_id, topic_id) REFERENCES topics(session_id, topic_id)
);
'''


@dataclass(frozen=True)
class Bundle:
    bundle_id: str
    session_id: str
    topic_id: str


def get_bundle(db, bundle_id):
    row = db.execute('SELECT bundle_id, session_id, topic_id FROM bundles WHERE bundle_id = ?',
                     (bundle_id,)).fetchone()
    if row is None:
        raise Fault(404, 'bundle_not_found')
    return Bundle(**dict(row))


def create_bundle(db, session_id, topic_value, question_ids):
    get_session(db, session_id)
    members = validate_members(db, session_id, question_ids)
    topic = resolve_topic(db, session_id, topic_value)
    number = db.execute('SELECT COALESCE(MAX(number), 0) + 1 FROM bundles').fetchone()[0]
    bundle_id = f'B-{number}'
    db.execute('INSERT INTO bundles VALUES (?, ?, ?, ?)', (number, bundle_id, session_id, topic.topic_id))
    save_members(db, bundle_id, members)
    return Bundle(bundle_id, session_id, topic.topic_id)
