from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

from issue.office_http import serve_office
from protocol import decode, encode, exchange
from room.room_http import serve_room


class ReplyLost(ConnectionError):
    pass


class Delivery:
    def __init__(self, exhibit, endpoint, method, path, payload):
        self.exhibit = exhibit
        self.endpoint = endpoint
        self.method = method
        self.path = path
        self.body = encode(payload)

    def send(self, *, drop_reply=False):
        status, raw = exchange(self.exhibit.ports[self.endpoint], self.method, self.path, decode(self.body))
        if drop_reply:
            # Drain the actual reply to synchronize with the server, then hide it from the caller.
            raise ReplyLost(self.endpoint)
        return status, decode(raw)


class Exhibit:
    def __init__(self):
        self.ports = {}
        self.running = {}

    def __enter__(self):
        self.directory = TemporaryDirectory(prefix='ferry-exhibit-')
        try:
            for endpoint in ('office', 'A', 'B'):
                self.restart(endpoint)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        try:
            for endpoint in reversed(tuple(self.running)):
                self.stop(endpoint)
        finally:
            self.directory.cleanup()

    def stop(self, endpoint):
        current = self.running.pop(endpoint, None)
        if current is not None:
            server, thread = current
            server.shutdown()
            server.server_close()
            thread.join()

    def restart(self, endpoint):
        self.stop(endpoint)
        path = Path(self.directory.name) / f'{endpoint}.sqlite'
        port = self.ports.get(endpoint, 0)
        if endpoint == 'office':
            server = serve_office(path, port)
        else:
            server = serve_room(path, endpoint, self.ports['office'], port)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        try:
            thread.start()
        except BaseException:
            server.server_close()
            raise
        self.running[endpoint] = server, thread
        self.ports[endpoint] = server.server_port

    def delay(self, endpoint, method, path, payload=None, *, query=None):
        if query:
            path = f'{path}?{urlencode(query)}'
        return Delivery(self, endpoint, method, path, payload)

    def request(self, endpoint, method, path, payload=None, *, query=None):
        return self.delay(endpoint, method, path, payload, query=query).send()
