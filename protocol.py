import http.client
import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qsl, urlsplit


ROOMS = ('A', 'B')
LOOPBACK = '127.0.0.1'
MAX_BODY = 4 * 1024 * 1024


class Problem(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.payload = {'error': code, **details}


def record(value, *fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise Problem(400, 'invalid_fields', fields=list(fields))
    return value


def record_optional(value, required, optional=()):
    allowed = (*required, *optional)
    if not isinstance(value, dict) or not set(required).issubset(value) or not set(value).issubset(allowed):
        raise Problem(400, 'invalid_fields', fields=list(required))
    return value


def array(value):
    if not isinstance(value, list):
        raise Problem(400, 'expected_array')
    return value


def text(value):
    if not isinstance(value, str) or not value:
        raise Problem(400, 'expected_identifier')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise Problem(400, 'invalid_identifier') from exc
    return value


def integer(value, minimum=None):
    if type(value) is not int or (minimum is not None and value < minimum):
        raise Problem(400, 'invalid_integer')
    return value


def room_name(value):
    if value not in ROOMS:
        raise Problem(400, 'invalid_room')
    return value


def numbered_id(value, prefix):
    digits = value[len(prefix):]
    if (value.startswith(prefix) and 0 < len(digits) <= 19
            and digits.isascii() and digits.isdecimal() and digits[0] != '0'):
        number = int(digits)
        if number <= 2**63 - 1:
            return number
    return None


def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(value)


def decode(value):
    try:
        return json.loads(value, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise Problem(400, 'invalid_json') from exc


@contextmanager
def database(path):
    connection = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        connection.execute('PRAGMA foreign_keys = ON')
        yield connection
    finally:
        connection.close()


@contextmanager
def atomic(db):
    db.execute('BEGIN IMMEDIATE')
    with db:
        yield


def exchange(port, method, path, payload=None):
    client = http.client.HTTPConnection(LOOPBACK, port, timeout=5)
    try:
        body = None if payload is None else encode(payload).encode('utf-8')
        client.request(method, path, body, {'Content-Type': 'application/json'})
        response = client.getresponse()
        return response.status, response.read()
    finally:
        client.close()


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle('GET')

    def do_POST(self):
        self._handle('POST')

    def _input(self, method):
        try:
            location = urlsplit(self.path)
            query = _unique_pairs(parse_qsl(location.query, keep_blank_values=True,
                                           strict_parsing=True, errors='strict', max_num_fields=20))
        except ValueError as exc:
            raise Problem(400, 'invalid_query') from exc
        if method == 'GET':
            return location.path, query
        if query:
            raise Problem(400, 'unexpected_query')
        try:
            size = int(self.headers.get('Content-Length', ''))
        except ValueError as exc:
            raise Problem(400, 'invalid_body_size') from exc
        if not 0 < size <= MAX_BODY:
            raise Problem(400, 'invalid_body_size')
        body = self.rfile.read(size)
        if len(body) != size:
            raise Problem(400, 'incomplete_body')
        return location.path, decode(body)

    def _handle(self, method):
        try:
            path, data = self._input(method)
            status, payload = 200, self.dispatch(method, path, data)
        except Problem as exc:
            status, payload = exc.status, exc.payload
        except sqlite3.Error as exc:
            self.log_error('SQLite operation failed: %s', type(exc).__name__)
            status, payload = 500, {'error': 'database_error'}
        body = encode(payload).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return
