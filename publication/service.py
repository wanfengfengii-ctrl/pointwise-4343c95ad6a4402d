import argparse
from dataclasses import asdict

from publication.commit import commit_submission, find_publication, list_publications
from publication.eligibility import register_bundle_assignment, resolve_reassignment
from publication.receipts import find_assignment_receipt
from publication.store import initialize_publication, publication_transaction
from wire import Fault, fields, json_server, text, text_list


class PublicationApplication:
    def __init__(self, database):
        self.database = database
        initialize_publication(database)
        self.routes = {
            '/publish': self._publish,
            '/internal/assign': self._assign,
            '/internal/reassign': self._reassign,
            '/internal/operation': self._operation,
            '/internal/publications': self._publications,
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
            return {'session_id': session_id, 'answers': [asdict(answer) for answer in list_publications(db, session_id)]}


def serve_publication(database, port=0):
    return json_server(PublicationApplication(database), port)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run the lecture publication desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8121)
    args = parser.parse_args()
    with serve_publication(args.db, args.port) as server:
        server.serve_forever()
