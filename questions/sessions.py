import json
from dataclasses import dataclass

from wire import Fault, canonical, text

SCHEMA = '''
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    enablement TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class Session:
    session_id: str
    name: str
    enablement: dict


def get_session(db, session_id):
    row = db.execute('SELECT name, enablement FROM sessions WHERE session_id = ?',
                     (session_id,)).fetchone()
    if row is None:
        raise Fault(404, 'session_not_found')
    return Session(session_id, row['name'], json.loads(row['enablement']))


def enable_session(db, session_id, name, enablement):
    session_id = text(session_id, 'session_id')
    name = text(name, 'name')
    if not isinstance(enablement, dict):
        raise Fault(400, 'invalid_enablement')
    encoded = canonical(enablement)
    row = db.execute('SELECT name, enablement FROM sessions WHERE session_id = ?',
                     (session_id,)).fetchone()
    if row is not None:
        if (row['name'], row['enablement']) != (name, encoded):
            raise Fault(409, 'session_conflict')
        return get_session(db, session_id)
    db.execute('INSERT INTO sessions VALUES (?, ?, ?)', (session_id, name, encoded))
    return Session(session_id, name, enablement)
