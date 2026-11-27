SCHEMA = '''
CREATE TABLE IF NOT EXISTS desk_refiles (
    session_id TEXT NOT NULL,
    refile_id TEXT NOT NULL,
    source_question_id TEXT NOT NULL,
    target_question_id TEXT NOT NULL,
    supplement_responder TEXT NOT NULL,
    PRIMARY KEY (session_id, refile_id)
);
'''


def refiled_questions(db, session_id):
    rows = db.execute('''
        SELECT source_question_id AS question_id, refile_id FROM desk_refiles WHERE session_id = ?
        UNION
        SELECT target_question_id AS question_id, refile_id FROM desk_refiles WHERE session_id = ?
    ''', (session_id, session_id))
    return {row['question_id']: row['refile_id'] for row in rows}


def apply_refiles(db, session_id, refiles):
    """Idempotently reconcile verified refile state into the desk work orders."""
    if not isinstance(refiles, list):
        return
    for item in refiles:
        if not isinstance(item, dict):
            continue
        keys = ('session_id', 'refile_id', 'source_question_id', 'target_question_id', 'supplement_responder')
        if any(not isinstance(item.get(key), str) or not item[key].strip() for key in keys) \
                or item['session_id'] != session_id:
            continue
        source, target = item['source_question_id'], item['target_question_id']
        known = db.execute('SELECT 1 FROM desk_refiles WHERE session_id = ? AND refile_id = ?',
                           (session_id, item['refile_id'])).fetchone()
        if known is None:
            db.execute('INSERT INTO desk_refiles VALUES (?, ?, ?, ?, ?)',
                       (session_id, item['refile_id'], source, target, item['supplement_responder']))
            # The lecture question A re-opens for the designated supplement responder.
            db.execute('''
                UPDATE assignments SET responder = ?, answer = NULL
                WHERE session_id = ? AND question_id = ?
            ''', (item['supplement_responder'], session_id, source))
            # The registration question B is now covered by the moved original answer.
            db.execute('UPDATE assignments SET answer = NULL WHERE session_id = ? AND question_id = ?',
                       (session_id, target))
