from dataclasses import dataclass

from questions.listing import resolve_question_ids
from wire import Fault, text_list

SCHEMA = '''
CREATE TABLE IF NOT EXISTS bundle_members (
    bundle_id TEXT NOT NULL REFERENCES bundles(bundle_id),
    question_id TEXT NOT NULL REFERENCES questions(question_id),
    position INTEGER NOT NULL,
    PRIMARY KEY (bundle_id, question_id),
    UNIQUE (bundle_id, position)
);
'''


@dataclass(frozen=True)
class BundleMember:
    question_id: str
    position: int


def validate_members(db, session_id, question_ids):
    identifiers = text_list(question_ids, 'question_ids')
    if len(set(identifiers)) != len(identifiers):
        raise Fault(400, 'duplicate_member')
    questions = resolve_question_ids(db, identifiers)
    for question in questions:
        if question.session_id != session_id:
            raise Fault(400, 'foreign_member', question_id=question.question_id)
    return [BundleMember(question_id, position) for position, question_id in enumerate(identifiers, 1)]


def save_members(db, bundle_id, members):
    db.executemany('INSERT INTO bundle_members VALUES (?, ?, ?)',
                   [(bundle_id, item.question_id, item.position) for item in members])


def list_members(db, bundle_id):
    rows = db.execute('SELECT question_id, position FROM bundle_members WHERE bundle_id = ? ORDER BY position',
                      (bundle_id,))
    return [BundleMember(**dict(row)) for row in rows]
