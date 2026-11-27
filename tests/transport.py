import threading
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from desk.service import serve_desk
from publication.service import serve_publication
from wire import Fault, LoopbackServer, read_payload, request_json, running, write_payload


class Relay:
    def __init__(self, destination):
        self.destination = destination
        self.lock = threading.Lock()
        self.next_action = None
        self.held = None

    def arm(self, path, action):
        if action not in ('hold', 'drop'):
            raise ValueError(action)
        with self.lock:
            if self.next_action is not None or self.held is not None:
                raise RuntimeError('relay already armed')
            self.next_action = (path, action)

    def _take(self, path, data):
        with self.lock:
            if self.next_action is None or self.next_action[0] != path:
                return None
            _, action = self.next_action
            self.next_action = None
            if action == 'hold':
                self.held = (path, data)
            return action

    def release(self):
        with self.lock:
            if self.held is None:
                raise RuntimeError('no request held')
            path, payload = self.held
            self.held = None
        return request_json(self.destination, path, payload)

    def server(self):
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                try:
                    data = read_payload(self)
                    action = relay._take(self.path, data)
                    if action == 'hold':
                        self.close_connection = True
                        return
                    result = request_json(relay.destination, self.path, data)
                    if action == 'drop':
                        self.close_connection = True
                        return
                    write_payload(self, 200, result)
                except Fault as error:
                    write_payload(self, error.status, error.body)

            def log_message(self, format, *args):
                pass

        return LoopbackServer(0, Handler)


class Desks:
    def __init__(self, directory):
        self.root = Path(directory)
        self.stack = ExitStack()

    def restart(self):
        self.stack.close()
        self.publication = self.stack.enter_context(running(serve_publication(self.root / 'publication.sqlite3')))
        self.relay = Relay(self.publication)
        self.relay_port = self.stack.enter_context(running(self.relay.server()))
        self.desk = self.stack.enter_context(running(serve_desk(self.root / 'desk.sqlite3', self.relay_port)))

    def close(self):
        self.stack.close()
