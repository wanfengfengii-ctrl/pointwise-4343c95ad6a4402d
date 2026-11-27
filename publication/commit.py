from dataclasses import dataclass

from publication.drafts import answer_payload, canonical_submission, parse_drafts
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
    original_question_id TEXT,
    refile_id TEXT,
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
    original_question_id: str | None = None
    refile_id: str | None = None


def find_publication(db, session_id, question_id):
    row = db.execute('SELECT * FROM published_answers WHERE session_id = ? AND question_id = ?',
                     (session_id, question_id)).fetchone()
    return PublishedAnswer(**dict(row)) if row is not None else None


def find_publication_by_sequence(db, session_id, sequence):
    row = db.execute('SELECT * FROM published_answers WHERE session_id = ? AND sequence = ?',
                     (session_id, sequence)).fetchone()
    return PublishedAnswer(**dict(row)) if row is not None else None


def next_sequence(db, session_id):
    return db.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM published_answers WHERE session_id = ?',
                      (session_id,)).fetchone()[0]


def list_publications(db, session_id):
    rows = db.execute('SELECT * FROM published_answers WHERE session_id = ? ORDER BY sequence', (session_id,))
    return [PublishedAnswer(**dict(row)) for row in rows]


def publication_view(db, session_id):
    """Current-attribution view; refiled sessions gain original_question_id/refile_id markers."""
    answers = list_publications(db, session_id)
    refiled = db.execute('SELECT 1 FROM refiles WHERE session_id = ? LIMIT 1', (session_id,)).fetchone() is not None
    view = []
    for answer in answers:
        item = answer_payload(answer)
        if refiled and 'original_question_id' not in item:
            item['original_question_id'] = answer.question_id
        view.append(item)
    return view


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
        db.execute('''
            INSERT INTO published_answers
            (session_id, question_id, bundle_id, responder, submission_id, sequence, text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (session_id, draft.question_id, bundle_id, responder, submission_id, sequence, draft.text))
        outcomes.append({'question_id': draft.question_id, 'status': 'published', 'answer': answer_payload(answer)})
    result = {'session_id': session_id, 'bundle_id': bundle_id, 'responder': responder,
              'submission_id': submission_id, 'outcomes': outcomes}
    save_submission_receipt(db, SubmissionReceipt(session_id, submission_id, params, result))
    return result
