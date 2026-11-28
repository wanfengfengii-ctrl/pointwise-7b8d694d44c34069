import argparse
import json
import signal
import unittest
from contextlib import contextmanager
from http.client import RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

from issue.office_http import OfficeHandler, serve_office
from protocol import LOOPBACK, decode, exchange
from tests.test_workday import install, issue, play, play_input, preview, sample_data, seed, successful
from tests.transport import Exhibit, ReplyLost


class ReplyGate(BaseHTTPRequestHandler):
    def forward(self):
        size = int(self.headers.get("Content-Length", "0"))
        payload = decode(self.rfile.read(size)) if size else None
        status, body = exchange(self.server.target, self.command, self.path, payload)
        if self.server.drop:
            self.server.dropped.append((self.command, status))
            self.close_connection = True
            return
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = forward


def run_thread(server):
    worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    worker.start()
    return worker


@contextmanager
def reply_gate(target):
    with ThreadingHTTPServer((LOOPBACK, 0), ReplyGate) as server:
        server.target, server.drop, server.dropped = target, False, []
        worker = run_thread(server)
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


class Baseline(unittest.TestCase):
    def test_reply_gate(self):
        exhibit = self.enterContext(Exhibit())
        sample = sample_data()
        seed(self, exhibit, sample)
        release = issue(self, exhibit, preview(self, exhibit, sample["capacities"]))
        order = release["orders"]["A"]
        install(self, exhibit, order)
        gate = self.enterContext(reply_gate(exhibit.ports["A"]))
        exhibit.stop("office")
        body = play_input(order, "relay-y", sample["frames"]["y"])
        gate.drop = True
        with self.assertRaises(RemoteDisconnected):
            exchange(gate.server_port, "POST", "/play", body)
        self.assertEqual(gate.dropped, [("POST", 200)])
        exhibit.restart("A")
        receipt = play(self, exhibit, order, "relay-y", sample["frames"]["y"])
        self.assertEqual(receipt, {"order_id": order["order_id"], "request_id": "relay-y",
                                   "sequence": 1, "frame": {**body["frame"], "sample": -3}})
        print(json.dumps({"lost_reply": "relay-y", "recovered_receipt": receipt}, ensure_ascii=False))


class Pilot(unittest.TestCase):
    def setUp(self):
        self.exhibit = self.enterContext(Exhibit())
        self.sample = sample_data()
        self.frames = self.sample["frames"]
        self.ok("office", "POST", "/recordings", self.sample["audio"])
        self.gate = self.enterContext(reply_gate(self.exhibit.ports["A"]))
        self.restart_office()

    def restart_office(self):
        self.exhibit.stop("office")
        db = Path(self.exhibit.directory.name) / "office.sqlite"
        server = serve_office(db, self.exhibit.ports["office"], room_a_port=self.gate.server_port)
        self.exhibit.running["office"] = server, run_thread(server)

    def ok(self, endpoint, method, path, body=None, *, query=None):
        return successful(self, self.exhibit, endpoint, method, path, body, query=query)

    def release_body(self, b="x", capacity=2):
        return {"version": self.sample["audio"]["version"], "capacity": capacity,
                "permissions": {"A": [self.frames["x"], self.frames["y"]], "B": [self.frames[b]]}}

    def load_pilot(self, capacity=2):
        release = self.ok("office", "POST", "/shared-releases", self.release_body(capacity=capacity))
        a, b = release["orders"]["A"], release["orders"]["B"]
        install(self, self.exhibit, a)
        install(self, self.exhibit, b)
        change = {"release_id": release["release_id"], "change_id": "change-1",
                  "frames": [self.frames["x"], self.frames["z"]]}
        return a, b, change

    def status(self, change):
        return self.ok("office", "GET", "/replacements", query={"change_id": change["change_id"]})

    def new_play(self, order, change):
        return {**play_input(order, "new-z", self.frames["z"]), "change_id": change["change_id"]}

    def test_union_by_source(self):
        status, _ = self.exhibit.request("office", "POST", "/shared-releases", self.release_body(b="w"))
        self.assertEqual(status, 409)
        a, b, _ = self.load_pilot()
        self.exhibit.stop("office")
        left = play(self, self.exhibit, a, "a-x", self.frames["x"])
        right = play(self, self.exhibit, b, "b-x", self.frames["x"])
        self.assertEqual(left["frame"], right["frame"])
        self.assertEqual((left["sequence"], right["sequence"]), (1, 1))

    def test_old_first(self):
        a, b, change = self.load_pilot()
        old = self.exhibit.delay("A", "POST", "/play", play_input(a, "old-y", self.frames["y"]))
        with self.assertRaises(ReplyLost):
            old.send(drop_reply=True)
        self.exhibit.restart("A")
        result = self.ok("office", "POST", "/replacements", change)
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(self.status(change), result)
        status, receipt = old.send()
        self.assertEqual(status, 200, receipt)
        self.assertEqual(receipt["sequence"], 1)
        self.assertEqual(self.exhibit.request("A", "POST", "/play", self.new_play(a, change))[0], 409)
        self.assertEqual(play(self, self.exhibit, a, "second-y", self.frames["y"])["sequence"], 2)
        self.assertEqual(play(self, self.exhibit, b, "b-x", self.frames["x"])["sequence"], 1)

    def test_old_play_with_spare_quota(self):
        a, _, change = self.load_pilot(capacity=3)
        original = play(self, self.exhibit, a, "old-y", self.frames["y"])
        result = self.ok("office", "POST", "/replacements", change)
        self.assertEqual(result["status"], "applied")
        self.assertEqual(play(self, self.exhibit, a, "old-y", self.frames["y"]), original)
        self.assertEqual(self.exhibit.request("A", "POST", "/play",
                         play_input(a, "new-y", self.frames["y"]))[0], 409)
        self.assertEqual(self.ok("A", "POST", "/play", self.new_play(a, change))["sequence"], 2)

    def test_change_first_with_lost_reply(self):
        a, b, change = self.load_pilot()
        late = self.exhibit.delay("A", "POST", "/play", play_input(a, "late-y", self.frames["y"]))
        self.gate.drop = True
        pending = self.ok("office", "POST", "/replacements", change)
        self.assertEqual(pending["status"], "pending")
        self.assertTrue(any(method == "POST" and 200 <= status < 300 for method, status in self.gate.dropped))
        self.exhibit.restart("A")
        self.restart_office()
        self.assertEqual(self.status(change)["status"], "pending")
        self.exhibit.stop("office")
        ax = play(self, self.exhibit, a, "a-x", self.frames["x"])
        bx = play(self, self.exhibit, b, "b-x", self.frames["x"])
        self.assertEqual(ax["frame"], bx["frame"])
        self.restart_office()
        self.gate.drop = False
        result = self.ok("office", "POST", "/replacements", change)
        self.assertEqual(result["status"], "applied")
        self.assertEqual(self.status(change), result)
        self.assertEqual(late.send()[0], 409)
        self.assertEqual(self.exhibit.request("A", "GET", "/receipt",
                         query={"order_id": a["order_id"], "request_id": "late-y"})[0], 404)
        self.exhibit.stop("office")
        z = self.ok("A", "POST", "/play", self.new_play(a, change))
        self.assertEqual(z["frame"], {**self.frames["z"], "sample": 0})
        self.assertEqual(z["sequence"], 2)
        self.restart_office()
        self.assertEqual(self.ok("office", "POST", "/replacements", change), result)
        changed = {**change, "frames": [self.frames["z"]]}
        self.assertEqual(self.exhibit.request("office", "POST", "/replacements", changed)[0], 409)
        print(json.dumps({"pending": pending, "applied": result, "receipts": [ax, bx, z]}, ensure_ascii=False))


class ReadyOffice(OfficeHandler):
    def dispatch(self, method, path, data):
        if (method, path) == ("GET", "/ready"):
            return {"ready": True, "ports": self.server.exhibit_ports}
        return super().dispatch(method, path, data)


def serve(host, port):
    if host != LOOPBACK:
        raise SystemExit("The exhibit only listens on 127.0.0.1")
    exhibit = Exhibit()
    exhibit.ports["office"] = port

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    with exhibit:
        office = exhibit.running["office"][0]
        office.exhibit_ports = exhibit.ports
        office.RequestHandlerClass = ReadyOffice
        Event().wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("baseline", "pilot", "demo", "serve"))
    parser.add_argument("--host", default=LOOPBACK)
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.mode == "serve":
        if args.port is None:
            parser.error("serve requires --port")
        return serve(args.host, args.port)
    if args.mode == "demo":
        suite = unittest.TestSuite([Pilot("test_change_first_with_lost_reply")])
    else:
        case = Baseline if args.mode == "baseline" else Pilot
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(case)
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
