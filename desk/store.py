import sqlite3
from contextlib import closing, contextmanager


def open_desk_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_desk(path):
    from agenda import groups, membership, topics
    from desk import assignments, refile
    from questions import intake, receipts, sessions
    from records import receipts as records

    owners = (sessions, intake, receipts, topics, groups, membership, assignments, refile, records)
    schema = '\n'.join(owner.SCHEMA for owner in owners)
    with closing(open_desk_database(path)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + schema + '\nCOMMIT;')


@contextmanager
def desk_transaction(path, *, write=True):
    with closing(open_desk_database(path)) as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with db:
            yield db
