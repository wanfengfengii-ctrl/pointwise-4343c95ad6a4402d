import json
import logging
import threading
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


class Fault(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.body = {'error': code, **details}


class Unreachable(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fields(value, required, optional=()):
    if not isinstance(value, dict):
        raise Fault(400, 'invalid_object')
    missing = sorted(set(required) - value.keys())
    extra = sorted(value.keys() - set(required) - set(optional))
    if missing or extra:
        raise Fault(400, 'invalid_fields', missing=missing, extra=extra)
    return value


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise Fault(400, 'invalid_text', field=name)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise Fault(400, 'invalid_text', field=name) from error
    return value


def text_list(value, name):
    if not isinstance(value, list) or not value:
        raise Fault(400, 'invalid_list', field=name)
    return [text(item, name) for item in value]


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _decode(raw):
    obj = json.loads(raw.decode('utf-8'), object_pairs_hook=_object)
    if not isinstance(obj, dict):
        raise ValueError('expected a JSON object')
    canonical(obj)
    return obj


def read_payload(handler):
    try:
        length = int(handler.headers.get('Content-Length', ''))
        if length < 0:
            raise ValueError('negative length')
        if length > 1024 * 1024:
            raise Fault(413, 'request_too_large')
        raw = handler.rfile.read(length)
        if len(raw) != length:
            raise ValueError('incomplete request')
        return _decode(raw)
    except (ValueError, RecursionError) as error:
        raise Fault(400, 'invalid_json') from error


def write_payload(handler, status, payload):
    data = canonical(payload).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def request_json(port, path, payload, timeout=5):
    request = Request(f'http://127.0.0.1:{port}{path}',
                      data=canonical(payload).encode('utf-8'),
                      headers={'Content-Type': 'application/json'}, method='POST')
    opener = build_opener(ProxyHandler({}))
    try:
        try:
            with opener.open(request, timeout=timeout) as response:
                return _decode(response.read())
        except HTTPError as error:
            with error:
                result = _decode(error.read())
            code = result.pop('error', None)
            if not isinstance(code, str):
                raise Unreachable(f'invalid error response on {path}')
            raise Fault(error.code, code, **result) from error
    except (OSError, HTTPException, ValueError, RecursionError) as error:
        raise Unreachable(f'no usable response on {path}') from error


class LoopbackServer(ThreadingHTTPServer):
    def __init__(self, port, handler):
        super().__init__(('127.0.0.1', port), handler)

    @property
    def port(self):
        return self.server_address[1]


def json_server(application, port):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                payload = application.handle(self.path, read_payload(self))
                status = 200
            except Fault as error:
                status, payload = error.status, error.body
            except Exception:
                logging.exception('Error handling %s', self.path)
                status, payload = 500, {'error': 'service_failure'}
            try:
                write_payload(self, status, payload)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def log_message(self, format, *args):
            logging.debug(format, *args)

    return LoopbackServer(port, Handler)


@contextmanager
def running(server):
    with server:
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            yield server.port
        finally:
            server.shutdown()
            thread.join()
