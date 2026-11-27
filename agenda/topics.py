from dataclasses import dataclass

from questions.sessions import get_session
from wire import Fault, fields, text

SCHEMA = '''
CREATE TABLE IF NOT EXISTS topics (
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    topic_id TEXT NOT NULL,
    title TEXT NOT NULL,
    PRIMARY KEY (session_id, topic_id)
);
'''


@dataclass(frozen=True)
class Topic:
    session_id: str
    topic_id: str
    title: str


def get_topic(db, session_id, topic_id):
    row = db.execute('SELECT title FROM topics WHERE session_id = ? AND topic_id = ?',
                     (session_id, topic_id)).fetchone()
    if row is None:
        raise Fault(404, 'topic_not_found')
    return Topic(session_id, topic_id, row['title'])


def resolve_topic(db, session_id, value):
    get_session(db, session_id)
    fields(value, ('topic_id', 'title'))
    topic_id = text(value['topic_id'], 'topic_id')
    title = text(value['title'], 'title')
    db.execute('INSERT INTO topics VALUES (?, ?, ?) ON CONFLICT (session_id, topic_id) DO NOTHING',
               (session_id, topic_id, title))
    topic = get_topic(db, session_id, topic_id)
    if topic.title != title:
        raise Fault(409, 'topic_conflict')
    return topic
