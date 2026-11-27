import sqlite3
from contextlib import closing, contextmanager


def open_publication_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_publication(path):
    from publication import commit, eligibility, receipts

    owners = (eligibility, commit, receipts)
    schema = '\n'.join(owner.SCHEMA for owner in owners)
    with closing(open_publication_database(path)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + schema + '\nCOMMIT;')


@contextmanager
def publication_transaction(path, *, write=True):
    with closing(open_publication_database(path)) as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with db:
            yield db
