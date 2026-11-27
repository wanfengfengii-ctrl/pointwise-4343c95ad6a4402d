from dataclasses import dataclass

from publication.commit import next_sequence
from publication.receipts import (SubmissionReceipt, find_refile_receipt, find_submission_receipt,
                                  save_refile_receipt, save_submission_receipt)
from wire import Fault, canonical

SCHEMA = '''
CREATE TABLE IF NOT EXISTS refiles (
    session_id TEXT NOT NULL,
    refile_id TEXT NOT NULL,
    source_question_id TEXT NOT NULL,
    target_question_id TEXT NOT NULL,
    source_sequence INTEGER NOT NULL,
    supplement_responder TEXT NOT NULL,
    created_at INTEGER PRIMARY KEY AUTOINCREMENT,
    UNIQUE (session_id, refile_id)
);
'''


@dataclass(frozen=True)
class RefileRecord:
    session_id: str
    refile_id: str
    source_question_id: str
    target_question_id: str
    source_sequence: int
    supplement_responder: str


def find_refile(db, session_id, refile_id):
    row = db.execute('SELECT * FROM refiles WHERE session_id = ? AND refile_id = ?',
                     (session_id, refile_id)).fetchone()
    if row is None:
        return None
    return RefileRecord(row['session_id'], row['refile_id'], row['source_question_id'],
                        row['target_question_id'], row['source_sequence'], row['supplement_responder'])


def list_refiles(db, session_id):
    rows = db.execute('SELECT * FROM refiles WHERE session_id = ? ORDER BY created_at', (session_id,))
    return [RefileRecord(row['session_id'], row['refile_id'], row['source_question_id'],
                         row['target_question_id'], row['source_sequence'], row['supplement_responder'])
            for row in rows]


def _rejected(session_id, refile_id, reason, submission_id=None):
    body = {'status': 'rejected', 'reason': reason, 'session_id': session_id, 'refile_id': refile_id}
    if submission_id is not None:
        body['submission_id'] = submission_id
    return body


def process_refile(db, command, find_publication, find_by_sequence):
    session_id = command['session_id']
    refile_id = command['refile_id']
    params = canonical(command)
    previous = find_refile_receipt(db, session_id, refile_id)
    if previous is not None:
        if previous['params'] != params:
            raise Fault(409, 'refile_conflict')
        return previous['result']
    source = find_by_sequence(db, session_id, command['source_sequence'])
    if source is None:
        raise Fault(404, 'source_answer_not_found')
    target_id = command['target_question_id']
    target_seat = db.execute('''
        SELECT bundle_id, responder, retired FROM eligibility
        WHERE session_id = ? AND question_id = ?
    ''', (session_id, target_id)).fetchone()
    if target_seat is None:
        raise Fault(404, 'target_assignment_not_found')
    source_question_id = source.question_id
    if target_id == source_question_id:
        raise Fault(400, 'same_question')
    if db.execute('SELECT 1 FROM refiles WHERE session_id = ?', (session_id,)).fetchone() is not None:
        result = _rejected(session_id, refile_id, 'already_refiled')
    else:
        target_answer = find_publication(db, session_id, target_id)
        if target_answer is not None:
            result = _rejected(session_id, refile_id, 'target_answered')
        else:
            db.execute('''
                UPDATE published_answers
                SET question_id = ?, original_question_id = ?, refile_id = ?
                WHERE session_id = ? AND sequence = ?
            ''', (target_id, source_question_id, refile_id, session_id, command['source_sequence']))
            db.execute('UPDATE eligibility SET retired = 1 WHERE session_id = ? AND question_id IN (?, ?)',
                       (session_id, source_question_id, target_id))
            db.execute('''
                INSERT INTO refiles
                (session_id, refile_id, source_question_id, target_question_id, source_sequence, supplement_responder)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (session_id, refile_id, source_question_id, target_id,
                  command['source_sequence'], command['supplement_responder']))
            result = {'status': 'refiled', **command, 'source_question_id': source_question_id}
    save_refile_receipt(db, session_id, refile_id, params, result)
    return result


def process_supplement(db, command, find_publication):
    session_id = command['session_id']
    refile_id = command['refile_id']
    submission_id = command['submission_id']
    refile = find_refile(db, session_id, refile_id)
    if refile is None:
        raise Fault(404, 'refile_not_found')
    params = canonical(command)
    submission = find_submission_receipt(db, session_id, submission_id)
    if submission is not None:
        if submission.params != params:
            raise Fault(409, 'submission_conflict')
        return submission.result
    seat = db.execute('''
        SELECT bundle_id, responder, retired FROM eligibility
        WHERE session_id = ? AND question_id = ?
    ''', (session_id, refile.source_question_id)).fetchone()
    if seat is None or seat['retired'] != 1:
        result = _rejected(session_id, refile_id, 'ineligible', submission_id)
    elif command['responder'] != refile.supplement_responder:
        result = _rejected(session_id, refile_id, 'ineligible', submission_id)
    elif find_publication(db, session_id, refile.source_question_id) is not None:
        result = _rejected(session_id, refile_id, 'already_published', submission_id)
    else:
        sequence = next_sequence(db, session_id)
        answer = {
            'session_id': session_id,
            'question_id': refile.source_question_id,
            'bundle_id': seat['bundle_id'],
            'responder': command['responder'],
            'submission_id': submission_id,
            'sequence': sequence,
            'text': command['text'],
            'refile_id': refile_id,
            'original_question_id': refile.source_question_id,
        }
        db.execute('''
            INSERT INTO published_answers
            (session_id, question_id, bundle_id, responder, submission_id, sequence, text,
             original_question_id, refile_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (session_id, answer['question_id'], answer['bundle_id'], answer['responder'],
              submission_id, sequence, answer['text'],
              answer['original_question_id'], answer['refile_id']))
        result = {'status': 'published', 'session_id': session_id, 'refile_id': refile_id,
                  'submission_id': submission_id, 'answer': answer}
    save_submission_receipt(db, SubmissionReceipt(session_id, submission_id, params, result), kind='supplement')
    return result
