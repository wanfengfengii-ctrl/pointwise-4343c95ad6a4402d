from dataclasses import asdict, dataclass

from publication.drafts import canonical_submission, parse_drafts
from publication.eligibility import bundle_session, classify_draft
from publication.receipts import SubmissionReceipt, find_submission_receipt, save_submission_receipt
from wire import Fault

SCHEMA = '''
CREATE TABLE IF NOT EXISTS published_answers (
    session_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    bundle_id TEXT NOT NULL,
    responder TEXT NOT NULL,
    submission_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (session_id, question_id),
    UNIQUE (session_id, sequence),
    FOREIGN KEY (bundle_id, session_id) REFERENCES publication_bundles(bundle_id, session_id)
);
'''


@dataclass(frozen=True)
class PublishedAnswer:
    session_id: str
    question_id: str
    bundle_id: str
    responder: str
    submission_id: str
    sequence: int
    text: str


def find_publication(db, session_id, question_id):
    row = db.execute('SELECT * FROM published_answers WHERE session_id = ? AND question_id = ?',
                     (session_id, question_id)).fetchone()
    return PublishedAnswer(**dict(row)) if row is not None else None


def list_publications(db, session_id):
    rows = db.execute('SELECT * FROM published_answers WHERE session_id = ? ORDER BY sequence', (session_id,))
    return [PublishedAnswer(**dict(row)) for row in rows]


def commit_submission(db, bundle_id, responder, submission_id, draft_data):
    drafts = parse_drafts(draft_data)
    session_id = bundle_session(db, bundle_id)
    params = canonical_submission(bundle_id, responder, drafts)
    prior = find_submission_receipt(db, session_id, submission_id)
    if prior is not None:
        if prior.params != params:
            raise Fault(409, 'submission_conflict')
        return prior.result
    sequence = db.execute('SELECT COALESCE(MAX(sequence), 0) FROM published_answers WHERE session_id = ?',
                          (session_id,)).fetchone()[0]
    outcomes = []
    for draft in drafts:
        original = find_publication(db, session_id, draft.question_id)
        reason = classify_draft(db, session_id, bundle_id, responder, draft.question_id, original)
        if reason is not None:
            outcomes.append({'question_id': draft.question_id, 'status': 'unpublished', 'reason': reason})
            continue
        sequence += 1
        answer = PublishedAnswer(session_id, draft.question_id, bundle_id, responder, submission_id,
                                 sequence, draft.text)
        db.execute('INSERT INTO published_answers VALUES (?, ?, ?, ?, ?, ?, ?)',
                   (session_id, draft.question_id, bundle_id, responder, submission_id, sequence, draft.text))
        outcomes.append({'question_id': draft.question_id, 'status': 'published', 'answer': asdict(answer)})
    result = {'session_id': session_id, 'bundle_id': bundle_id, 'responder': responder,
              'submission_id': submission_id, 'outcomes': outcomes}
    save_submission_receipt(db, SubmissionReceipt(session_id, submission_id, params, result))
    return result
