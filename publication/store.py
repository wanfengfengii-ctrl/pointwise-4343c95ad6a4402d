import sqlite3
from contextlib import closing, contextmanager


def open_publication_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def _migrate(db):
    columns = {row['name'] for row in db.execute('PRAGMA table_info(published_answers)')}
    if columns and 'original_question_id' not in columns:
        db.execute('ALTER TABLE published_answers ADD COLUMN original_question_id TEXT')
    if columns and 'refile_id' not in columns:
        db.execute('ALTER TABLE published_answers ADD COLUMN refile_id TEXT')
    seat_columns = {row['name'] for row in db.execute('PRAGMA table_info(eligibility)')}
    if seat_columns and 'retired' not in seat_columns:
        db.execute('ALTER TABLE eligibility ADD COLUMN retired INTEGER NOT NULL DEFAULT 0')
    submission_columns = {row['name'] for row in db.execute('PRAGMA table_info(submission_receipts)')}
    if submission_columns and 'kind' not in submission_columns:
        db.execute("ALTER TABLE submission_receipts ADD COLUMN kind TEXT NOT NULL DEFAULT 'publish'")


def initialize_publication(path):
    from publication import commit, eligibility, receipts, refile

    owners = (eligibility, commit, receipts, refile)
    schema = '\n'.join(owner.SCHEMA for owner in owners)
    with closing(open_publication_database(path)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + schema + '\nCOMMIT;')
        _migrate(db)


@contextmanager
def publication_transaction(path, *, write=True):
    with closing(open_publication_database(path)) as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with db:
            yield db
