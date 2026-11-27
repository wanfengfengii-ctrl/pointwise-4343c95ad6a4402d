import argparse
import json
from dataclasses import asdict

from agenda.groups import create_bundle
from agenda.preview import build_bundle_preview
from desk.assignments import begin_assignment, find_desk_operation
from desk.reassignment import begin_reassignment
from desk.reconcile import apply_publication_results, reconcile_operation
from desk.refile import apply_refiles, refiled_questions
from desk.store import desk_transaction, initialize_desk
from desk.worklist import find_pending_operations, get_worklist
from questions.intake import accept_question, get_question
from questions.listing import list_questions
from questions.sessions import enable_session, get_session
from records.by_question import lookup_answer
from records.close import close_session
from records.receipts import load_session_record
from wire import Fault, Unreachable, fields, json_server, request_json, text


class PublicationClient:
    def __init__(self, port):
        self.port = port

    def _call(self, path, data):
        try:
            return request_json(self.port, path, data)
        except Fault as error:
            raise Unreachable(f'publication rejected {path}') from error

    def register_assignment(self, command):
        return self._call('/internal/assign', command)

    def apply_reassignment(self, command):
        return self._call('/internal/reassign', command)

    def read_operation(self, session_id, operation_id):
        return self._call('/internal/operation', {'session_id': session_id, 'operation_id': operation_id})

    def read_publications(self, session_id):
        reply = self._call('/internal/publications', {'session_id': session_id})
        if reply.get('session_id') != session_id or not isinstance(reply.get('answers'), list):
            raise Unreachable('invalid publication view')
        return reply['answers']

    def read_refiles(self, session_id):
        reply = self._call('/internal/refiles', {'session_id': session_id})
        if reply.get('session_id') != session_id or not isinstance(reply.get('refiles'), list):
            raise Unreachable('invalid refile view')
        return reply['refiles']


class DeskApplication:
    def __init__(self, database, publication):
        self.database = database
        self.publication = publication
        initialize_desk(database)
        self.routes = {
            '/session': self._session, '/question': self._question, '/questions': self._questions,
            '/bundle': self._bundle, '/preview': self._preview, '/assign': self._assign,
            '/reassign': self._reassign, '/worklist': self._worklist, '/close': self._close,
            '/lookup': self._lookup,
        }

    def handle(self, path, data):
        route = self.routes.get(path)
        if route is None:
            raise Fault(404, 'route_not_found')
        return route(data)

    def _session(self, data):
        fields(data, ('session_id', 'name', 'enablement'))
        with desk_transaction(self.database) as db:
            return asdict(enable_session(db, data['session_id'], data['name'], data['enablement']))

    def _question(self, data):
        fields(data, ('session_id', 'receipt_id', 'text'))
        with desk_transaction(self.database) as db:
            receipt = accept_question(db, text(data['session_id'], 'session_id'), data['receipt_id'], data['text'])
            return asdict(receipt)

    def _questions(self, data):
        fields(data, ('session_id',), ('question_id',))
        session_id = text(data['session_id'], 'session_id')
        with desk_transaction(self.database, write=False) as db:
            if 'question_id' in data:
                get_session(db, session_id)
                question = get_question(db, text(data['question_id'], 'question_id'))
                if question.session_id != session_id:
                    raise Fault(404, 'question_not_found')
                return asdict(question)
            return {'questions': [asdict(question) for question in list_questions(db, session_id)]}

    def _bundle(self, data):
        fields(data, ('session_id', 'topic', 'question_ids'))
        with desk_transaction(self.database) as db:
            bundle = create_bundle(db, text(data['session_id'], 'session_id'), data['topic'], data['question_ids'])
            return asdict(build_bundle_preview(db, bundle.bundle_id))

    def _preview(self, data):
        fields(data, ('bundle_id',))
        with desk_transaction(self.database, write=False) as db:
            return asdict(build_bundle_preview(db, text(data['bundle_id'], 'bundle_id')))

    def _assign(self, data):
        fields(data, ('bundle_id', 'operation_id', 'responder'))
        with desk_transaction(self.database) as db:
            operation = begin_assignment(db, text(data['bundle_id'], 'bundle_id'),
                                         text(data['operation_id'], 'operation_id'), text(data['responder'], 'responder'))
        return self._drive(operation, self.publication.register_assignment)

    def _reassign(self, data):
        fields(data, ('session_id', 'question_id', 'operation_id', 'new_responder'))
        with desk_transaction(self.database) as db:
            operation = begin_reassignment(db, text(data['session_id'], 'session_id'),
                                           text(data['question_id'], 'question_id'),
                                           text(data['operation_id'], 'operation_id'),
                                           text(data['new_responder'], 'new_responder'))
        return self._drive(operation, self.publication.apply_reassignment)

    def _sync_refiles(self, db, session_id):
        try:
            apply_refiles(db, session_id, self.publication.read_refiles(session_id))
        except Unreachable:
            pass

    def _drive(self, operation, send):
        if operation.result is not None:
            return operation.view()
        try:
            envelope = send(operation.command)
        except Unreachable:
            envelope = None
        with desk_transaction(self.database) as db:
            self._sync_refiles(db, operation.session_id)
            return reconcile_operation(db, operation, envelope).view()

    def _operation_view(self, session_id, operation_id):
        with desk_transaction(self.database, write=False) as db:
            get_session(db, session_id)
            operation = find_desk_operation(db, session_id, operation_id)
            if operation is None:
                raise Fault(404, 'operation_not_found')
        if operation.result is not None:
            return operation.view()
        try:
            envelope = self.publication.read_operation(session_id, operation_id)
        except Unreachable:
            envelope = None
        with desk_transaction(self.database) as db:
            self._sync_refiles(db, session_id)
            return reconcile_operation(db, operation, envelope).view()

    def _worklist(self, data):
        fields(data, ('session_id',), ('responder', 'operation_id'))
        session_id = text(data['session_id'], 'session_id')
        if 'operation_id' in data:
            if 'responder' in data:
                raise Fault(400, 'ambiguous_worklist')
            return self._operation_view(session_id, text(data['operation_id'], 'operation_id'))
        responder = text(data['responder'], 'responder') if 'responder' in data else None
        with desk_transaction(self.database) as db:
            get_session(db, session_id)
            try:
                answers = self.publication.read_publications(session_id)
            except Unreachable:
                checked = False
            else:
                try:
                    apply_refiles(db, session_id, self.publication.read_refiles(session_id))
                except Unreachable:
                    pass
                apply_publication_results(db, session_id, answers)
                # A verified refile retires the old assignments; settle any reassignment
                # still open on those questions so the host can clear them, while other
                # pending operations keep waiting for an explicit by-number lookup.
                touched = refiled_questions(db, session_id)
                if touched:
                    for row in find_pending_operations(db, session_id):
                        if row['kind'] != 'reassign':
                            continue
                        command = json.loads(row['command'])
                        if command.get('question_id') not in touched:
                            continue
                        operation = find_desk_operation(db, session_id, row['operation_id'])
                        try:
                            envelope = self.publication.read_operation(session_id, row['operation_id'])
                        except Unreachable:
                            continue
                        reconcile_operation(db, operation, envelope)
                checked = True
            items = [asdict(item) for item in get_worklist(db, session_id, responder)]
            for item in items:
                if item['refile_id'] is None:
                    item.pop('refile_id')
            return {'items': items, 'publication_checked': checked}

    def _close(self, data):
        fields(data, ('session_id',))
        with desk_transaction(self.database) as db:
            record = close_session(db, text(data['session_id'], 'session_id'),
                                   self.publication.read_publications, self.publication.read_refiles)
            return record.directory()

    def _lookup(self, data):
        fields(data, ('session_id',), ('question_id',))
        session_id = text(data['session_id'], 'session_id')
        with desk_transaction(self.database, write=False) as db:
            get_session(db, session_id)
            record = load_session_record(db, session_id)
            if 'question_id' not in data:
                return record.directory()
            return lookup_answer(record, text(data['question_id'], 'question_id'))


def serve_desk(database, publication_port, port=0):
    return json_server(DeskApplication(database, PublicationClient(publication_port)), port)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run the lecture question desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8120)
    parser.add_argument('--publication-port', type=int, default=8121)
    args = parser.parse_args()
    with serve_desk(args.db, args.publication_port, args.port) as server:
        server.serve_forever()
