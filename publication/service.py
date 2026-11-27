import argparse
from dataclasses import asdict

from publication.commit import (commit_submission, find_publication, find_publication_by_sequence,
                                publication_view)
from publication.eligibility import register_bundle_assignment, resolve_reassignment
from publication.receipts import find_assignment_receipt
from publication.refile import list_refiles, process_refile, process_supplement
from publication.store import initialize_publication, publication_transaction
from wire import Fault, fields, json_server, text, text_list


class PublicationApplication:
    def __init__(self, database):
        self.database = database
        initialize_publication(database)
        self.routes = {
            '/publish': self._publish,
            '/refile': self._refile,
            '/supplement': self._supplement,
            '/internal/assign': self._assign,
            '/internal/reassign': self._reassign,
            '/internal/operation': self._operation,
            '/internal/publications': self._publications,
            '/internal/refiles': self._refiles,
        }

    def handle(self, path, data):
        route = self.routes.get(path)
        if route is None:
            raise Fault(404, 'route_not_found')
        return route(data)

    def _publish(self, data):
        fields(data, ('bundle_id', 'responder', 'submission_id', 'drafts'))
        with publication_transaction(self.database) as db:
            return commit_submission(db, text(data['bundle_id'], 'bundle_id'),
                                     text(data['responder'], 'responder'),
                                     text(data['submission_id'], 'submission_id'), data['drafts'])

    def _refile(self, data):
        names = ('session_id', 'refile_id', 'target_question_id', 'supplement_responder')
        fields(data, (*names, 'source_sequence'))
        command = {name: text(data[name], name) for name in names}
        sequence = data['source_sequence']
        if type(sequence) is not int or sequence <= 0:
            raise Fault(400, 'invalid_sequence')
        command['source_sequence'] = sequence
        with publication_transaction(self.database) as db:
            return process_refile(db, command, find_publication, find_publication_by_sequence)

    def _supplement(self, data):
        names = ('session_id', 'refile_id', 'responder', 'submission_id', 'text')
        fields(data, names)
        command = {name: text(data[name], name) for name in names}
        with publication_transaction(self.database) as db:
            return process_supplement(db, command, find_publication)

    def _assign(self, data):
        names = ('session_id', 'bundle_id', 'operation_id', 'responder')
        fields(data, (*names, 'question_ids'))
        command = {name: text(data[name], name) for name in names}
        members = text_list(data['question_ids'], 'question_ids')
        if len(set(members)) != len(members):
            raise Fault(400, 'duplicate_member')
        command['question_ids'] = members
        with publication_transaction(self.database) as db:
            return register_bundle_assignment(db, command)

    def _reassign(self, data):
        names = ('session_id', 'bundle_id', 'operation_id', 'question_id', 'new_responder')
        fields(data, names)
        command = {name: text(data[name], name) for name in names}
        with publication_transaction(self.database) as db:
            return resolve_reassignment(db, command, find_publication)

    def _operation(self, data):
        fields(data, ('session_id', 'operation_id'))
        with publication_transaction(self.database, write=False) as db:
            receipt = find_assignment_receipt(db, text(data['session_id'], 'session_id'),
                                              text(data['operation_id'], 'operation_id'))
            return receipt if receipt is not None else {'status': 'unknown'}

    def _publications(self, data):
        fields(data, ('session_id',))
        session_id = text(data['session_id'], 'session_id')
        with publication_transaction(self.database, write=False) as db:
            return {'session_id': session_id, 'answers': publication_view(db, session_id)}

    def _refiles(self, data):
        fields(data, ('session_id',))
        session_id = text(data['session_id'], 'session_id')
        with publication_transaction(self.database, write=False) as db:
            return {'session_id': session_id, 'refiles': [asdict(item) for item in list_refiles(db, session_id)]}


def serve_publication(database, port=0):
    return json_server(PublicationApplication(database), port)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run the lecture publication desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8121)
    args = parser.parse_args()
    with serve_publication(args.db, args.port) as server:
        server.serve_forever()
