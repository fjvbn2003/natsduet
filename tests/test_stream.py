"""A pair of in-process NATS servers, including protocol and write races."""

import base64
import contextlib
import json
import runpy
import secrets
import socketserver
import threading
import unittest
from types import SimpleNamespace

from runtime import TOOL, command, report

STREAM = "ORDERS"
TRACE = b"NATS/1.0\r\nX-Trace: first\r\nX-Trace: second\r\n\r\n"


def event(seq, body=b"event", subject="orders.created", headers=None):
    msg = {"subject": subject, "seq": seq, "time": "2026-01-02T00:00:00Z"}
    if body:
        msg["data"] = base64.b64encode(body).decode()
    if headers:
        msg["hdrs"] = base64.b64encode(headers).decode()
    return msg


class Peer(socketserver.StreamRequestHandler):
    def send(self, line):
        self.wfile.write(line + b"\r\n")

    def handle(self):
        s = self.server
        info = dict(
            server_id=s.ident,
            version="2.15",
            headers=True,
            jetstream=True,
            max_payload=s.max_payload,
            tls_required=s.tls_required,
        )
        self.send(b"INFO " + json.dumps(info).encode())
        subs = {}
        while True:
            line = self.rfile.readline(10000)
            if not line:
                return
            parts = line.strip().split()
            op = parts[0]
            if op == b"CONNECT":
                s.connect.append(json.loads(line.split(b" ", 1)[1]))
            elif op == b"PING":
                self.send(b"PONG")
            elif op == b"SUB":
                subs[parts[1]] = parts[-1]
            elif op in (b"PONG", b"UNSUB"):
                continue
            elif op in (b"PUB", b"HPUB"):
                subject, reply = parts[1:3]
                data = self.rfile.read(int(parts[-1]))
                if self.rfile.read(2) != b"\r\n":
                    return
                size = int(parts[-2]) if op == b"HPUB" else 0
                result = self.dispatch(subject, data[size:], data[:size])
                if result is None:
                    return
                sid = subs[reply]
                if s.bad_sid:
                    sid = b"999"
                self.send(b"PING")
                encoded = json.dumps(result).encode()
                pre = b"MSG " + reply + b" " + sid + b" "
                if s.long_reply:
                    self.send(pre + b"99999999999")
                    return
                self.send(pre + str(len(encoded)).encode() + b"\r\n" + encoded)
            else:
                return

    def dispatch(self, subject, payload, headers):
        s = self.server
        if subject == b"$JS.API.STREAM.INFO.ORDERS":
            s.probes += 1
            n = len(s.events)
            state = dict(messages=n, bytes=n * 30, first_seq=1 if n else 0, last_seq=n, consumer_count=0)
            state.update(s.overrides)
            if s.moving and s.probes > 1:
                state["last_seq"] += 1
            return dict(config=s.config, created=s.created, state=state)
        if subject == b"$JS.API.STREAM.MSG.GET.ORDERS":
            seq = json.loads(payload)["seq"]
            s.reads.append(seq)
            return {"message": s.events[seq - 1]}
        s.publishes.append((subject, payload, headers))
        n = len(s.events)
        if (
            b"Nats-Expected-Stream: ORDERS\r\n" not in headers
            or b"Nats-Expected-Last-Sequence: " + str(n).encode() + b"\r\n" not in headers
            or s.ack == "race"
        ):
            return {"error": {"code": 400, "description": "wrong last sequence"}}
        s.events.append(
            event(n + 1, b"corrupt" if s.ack == "corrupt" else payload, subject.decode(), headers)
        )
        if s.ack == "lost":
            return None
        return dict(
            stream="WRONG" if s.ack == "wrong" else "ORDERS",
            seq=n + 2 if s.ack == "sequence" else n + 1,
            duplicate=s.ack == "duplicate",
        )


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True


def start_peer(on_cleanup):
    s = Server(("127.0.0.1", 0), Peer)
    s.ident = "N" + secrets.token_hex(26)
    s.created = "2026-01-01T00:00:00Z"
    s.url = "nats://127.0.0.1:%d/ORDERS" % s.server_address[1]
    s.max_payload = 1 << 20
    s.config = dict(
        name=STREAM,
        subjects=["orders.>"],
        retention="limits",
        storage="file",
        num_replicas=1,
        max_msgs=-1,
        max_bytes=-1,
        max_msgs_per_subject=-1,
        max_msg_size=-1,
        max_age=0,
        discard="old",
    )
    s.overrides = {}
    s.events = []
    s.ack = ""
    s.probes = 0
    s.reads = []
    s.connect = []
    s.publishes = []
    s.moving = s.tls_required = s.bad_sid = s.long_reply = False
    on_cleanup(s.server_close)
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    on_cleanup(s.shutdown)
    return s


class Streams(unittest.TestCase):
    def setUp(self):
        self.a, self.b = start_peer(self.addCleanup), start_peer(self.addCleanup)
        self.a.events = [
            event(1, b"private payload", headers=TRACE),
            event(2, b""),
            event(3, b"\0\xff\r\n"),
        ]
        self.args = [self.a.url, self.b.url]

    def plan(self, status=0):
        return report("plan", *self.args, status=status)

    def apply(self, digest, status=0):
        return command("apply", *self.args, "--isolated", "--approve", digest, status=status)

    def test_ordered_copy_from_a_matching_prefix_and_repeat(self):
        self.b.events = self.a.events[:1]
        p = self.plan()
        self.assertEqual(p["metrics"]["pending_messages"], 2)
        self.assertEqual(self.a.publishes + self.b.publishes, [])
        self.apply(p["approval"])
        self.assertEqual([x[1] for x in self.b.publishes], [b"", b"\0\xff\r\n"])
        self.assertTrue(report("check", *self.args)["healthy"])
        command("verify", *self.args)
        self.apply(self.plan()["approval"])
        self.assertEqual(len(self.b.publishes), 2)
        self.assertEqual(self.a.publishes, [])

    def test_repeated_headers_and_message_id_are_preserved(self):
        self.a.events[0] = event(1, headers=TRACE[:-2] + b"Nats-Msg-Id: origin1\r\n\r\n")
        self.apply(self.plan()["approval"])
        head = self.b.publishes[0][2]
        self.assertIn(b"X-Trace: first\r\nX-Trace: second", head)
        self.assertIn(b"Nats-Msg-Id: origin1", head)
        self.assertTrue(report("check", *self.args)["healthy"])

    def test_divergent_prefix_and_ahead_standby_block_replay(self):
        for rows, reason in (
            ([event(1, b"different")], "divergent_messages"),
            (self.a.events + [event(4)], "target_ahead"),
        ):
            self.b.events = rows
            p = self.plan(1)
            self.assertTrue(p["blocked"])
            self.assertNotIn("approval", p)
            self.assertIn(reason, report("check", *self.args, status=1)["reasons"])
            self.apply("0" * 64, 1)
            self.assertEqual(self.b.publishes, [])

    def test_deleted_head_gap_and_reset_are_refused_before_fetch(self):
        for override in (
            dict(first_seq=2, last_seq=4),
            dict(last_seq=4),
            dict(num_deleted=1),
            dict(messages=0, first_seq=4, last_seq=3),
        ):
            self.a.overrides = override
            command("plan", *self.args, status=1)
        self.assertEqual(self.a.reads, [])

    def test_changed_message_or_server_expires_review(self):
        p = self.plan()
        self.a.events[2] = event(3, b"changed")
        self.apply(p["approval"], 1)
        p = self.plan()
        self.b.ident = "N" + secrets.token_hex(26)
        self.apply(p["approval"], 1)
        self.assertEqual(self.b.publishes, [])

    def test_preconditions_must_be_in_the_publish_and_ack_must_match(self):
        for fault in ("race", "wrong", "sequence", "duplicate", "lost"):
            self.b.events = []
            self.b.publishes = []
            self.b.ack = fault
            with self.subTest(fault=fault):
                self.apply(self.plan()["approval"], 1)
                self.assertEqual(len(self.b.publishes), 1)
        self.b.ack = ""
        self.assertEqual(self.plan()["metrics"]["pending_messages"], 2)
        self.apply(self.plan()["approval"])
        self.assertEqual(len(self.b.publishes), 3)

    def test_read_back_catches_a_false_ack(self):
        self.b.ack = "corrupt"
        self.apply(self.plan()["approval"], 1)
        self.assertGreater(len(self.b.reads), 0)

    def test_operational_headers_are_not_replayed(self):
        for field in (
            b"Nats-Rollup: all",
            b"Nats-Msg-Ttl: 1s",
            b"Nats-Schedule: @at 12",
            b"Bad\rLine: test",
        ):
            self.a.events[0] = event(1, headers=b"NATS/1.0\r\n" + field + b"\r\n\r\n")
            command("plan", *self.args, status=1)
        self.assertEqual(self.b.publishes, [])

    def test_publish_preconditions_are_not_carried_over(self):
        # NATS checks these once, when the message is first published, and stores them.
        plain = self.plan()
        self.a.events[1] = event(2, b"", headers=b"NATS/1.0\r\nNats-Expected-Last-Msg-Id: a\r\n\r\n")
        head = (
            TRACE[:-2]
            + b"Nats-Expected-Last-Subject-Sequence: 2\r\n"
            + b"Nats-Expected-Last-Subject-Sequence-Subject: orders.*\r\nX-Last: yes\r\n\r\n"
        )
        self.a.events[2] = event(3, b"\0\xff\r\n", headers=head)
        p = self.plan()
        self.assertNotEqual(p["source_sha256"], plain["source_sha256"])
        self.apply(p["approval"])
        condition = b"Nats-Expected-Stream: ORDERS\r\nNats-Expected-Last-Sequence: "
        self.assertEqual(
            [x[2] for x in self.b.publishes[1:]],
            [b"NATS/1.0\r\n" + condition + b"1\r\n\r\n", TRACE[:-2] + b"X-Last: yes\r\n" + condition + b"2\r\n\r\n"],
        )
        command("verify", *self.args)
        self.assertTrue(report("check", *self.args)["healthy"])
        self.assertTrue(self.audit(p["standby_sha256"]))
        # Every other header still counts.
        self.a.events[2] = event(3, b"\0\xff\r\n", headers=head.replace(b"yes", b"no"))
        self.assertEqual(report("check", *self.args, status=1)["reasons"], ["divergent_messages"])

    def test_refused_message_is_named_by_its_sequence(self):
        for value, expected in (
            (event(2, headers=b"NATS/1.0\r\nNats-Rollup: sub\r\n\r\n"), "unsupported header Nats-Rollup"),
            (event(2, headers=b"NATS/1.0\r\nnats-expected-stream: X\r\n\r\n"), "unsupported header nats-expected-stream"),
            (event(2, subject="private.subject"), "subject outside the configured scope"),
            (dict(event(2), data="**"), "invalid base64 data"),
        ):
            self.a.events[1] = value
            with self.subTest(expected=expected):
                with self.assertRaises(RuntimeError) as caught:
                    self.plan()
                self.assertIn("message 2: " + expected, str(caught.exception))
                self.assertNotIn("private", str(caught.exception))
                self.assertEqual(report("check", *self.args, status=1)["reasons"], ["source_invalid"])

    def test_same_id_twice_is_ambiguous(self):
        head = b"NATS/1.0\r\nNats-Msg-Id: repeat\r\n\r\n"
        self.a.events = [event(1, headers=head), event(2), event(3, headers=head)]
        with self.assertRaisesRegex(RuntimeError, "message 3: same Nats-Msg-Id as message 1"):
            self.plan()

    def test_unexpected_subject_or_sequence_and_invalid_base64(self):
        for item in (
            event(1, subject="$JS.API.STREAM.DELETE.X"),
            event(1, subject="other"),
            event(1, subject="orders.bad\r\nPING"),
            event(77),
            dict(event(1), data="**"),
        ):
            self.a.events[0] = item
            command("plan", *self.args, status=1)
        self.assertEqual(self.b.publishes, [])

    def test_reject_eviction_side_effects_topology_and_consumers(self):
        initial = self.b.config.copy()
        for change in (
            dict(max_age=1),
            dict(max_bytes=10000),
            dict(retention="workqueue"),
            dict(num_replicas=3),
            dict(storage="memory"),
            dict(republish={"dest": "other"}),
            dict(sources=[{}]),
            dict(mirror={"name": "X"}),
            dict(subject_transform={"dest": "x"}),
            dict(sealed=True),
        ):
            self.b.config = dict(initial, **change)
            with self.subTest(change=change):
                command("plan", *self.args, status=1)
        self.b.config = initial
        self.b.overrides["consumer_count"] = 1
        command("plan", *self.args, status=1)

    def test_subject_sets_and_identities_must_match_the_plan_constraints(self):
        self.b.config["subjects"] = ["orders.created"]
        self.assertIn("stream_mismatch", report("check", *self.args, status=1)["reasons"])
        self.b.config["subjects"] = ["orders.>"]
        self.b.ident = self.a.ident
        self.assertIn("identity_mismatch", report("check", *self.args, status=1)["reasons"])

    def test_message_count_size_and_target_ceiling(self):
        command("plan", *self.args, "--max-messages", 2, status=1)
        self.assertEqual(self.a.reads, [])
        command("plan", *self.args, "--max-bytes", 3, status=1)
        self.b.config["max_msg_size"] = 30
        command("plan", *self.args, status=1)

    def test_changing_stream_bad_framing_and_suspicious_length_are_refused(self):
        self.a.moving = True
        command("plan", *self.args, status=1)
        self.a.moving = False
        self.a.bad_sid = True
        command("plan", *self.args, status=1)
        self.a.bad_sid = False
        self.a.long_reply = True
        command("plan", *self.args, status=1)

    def test_no_secrets_or_subjects_in_health_or_digests(self):
        env = {"NATSDUET_A_TOKEN": "tokenA", "NATSDUET_B_USER": "userB", "NATSDUET_B_PASSWORD": "secretB"}
        p = command("plan", *self.args, "--json", env=env)
        self.assertEqual(self.a.connect[0].get("auth_token"), "tokenA")
        self.assertEqual(self.b.connect[0].get("pass"), "secretB")
        report1 = command("check", *self.args, "--prometheus", status=1)
        report2 = report("check", *self.args, status=1)
        self.assertEqual(report2["reasons"], ["pending_messages"])
        self.assertIn("natsduet_healthy 0", report1)
        for secret in ["tokenA", "secretB", "private payload", "X-Trace", "orders.created"]:
            self.assertNotIn(secret, p + report1 + json.dumps(report2))

    def test_connect_credentials_never_sent_on_tls_mismatch(self):
        self.a.tls_required = True
        command("plan", *self.args, env={"NATSDUET_A_TOKEN": "secret"}, status=1)
        self.assertEqual(self.a.connect, [])

    def test_isolation_confirmation_and_safe_urls_are_required(self):
        command("apply", *self.args, "--approve", "a" * 64, status=2)
        command("plan", self.a.url, self.a.url, status=2)
        for url in (
            "nats://127.0.0.1:4222/$JS.API",
            "nats://u:pw@127.0.0.1:4222/X",
            "nats://example.org:4222/X",
            "nats://127.0.0.1:4222/X?token=bad",
        ):
            command("plan", url, self.b.url, status=2)
        self.assertEqual(self.a.publishes + self.b.publishes, [])

    def test_offline_standby_audit_binds_sequence_payload_subject_and_headers(self):
        p = self.plan()
        digest = p["standby_sha256"]
        self.assertNotEqual(digest, p["approval"])
        self.assertNotEqual(digest, p["source_sha256"])
        self.apply(p["approval"])
        self.assertEqual(self.plan()["standby_sha256"], digest)
        before = (self.a.probes, len(self.a.connect), len(self.b.publishes))

        def inspect(status=0):
            return report(
                "audit",
                self.b.url,
                "--expect-sha256",
                digest,
                status=status,
                env={"NATSDUET_A_PASSWORD": "incomplete"},
            )

        receipt = inspect()
        self.assertTrue(receipt["verified"])
        self.assertEqual(receipt["metrics"], dict(messages=3))
        self.assertNotIn("private", json.dumps(receipt))
        self.assertNotIn("orders", json.dumps(receipt))
        first = self.b.events[0]
        for suspect in (
            event(1, b"private payloaD", headers=TRACE),
            event(1, b"private payload", subject="orders.deletion", headers=TRACE),
            event(1, b"private payload", headers=TRACE.replace(b"second", b"third")),
            event(1, b"private payload", headers=TRACE.replace(b"second", b"first")),
        ):
            self.b.events[0] = suspect
            self.assertFalse(inspect(1)["verified"])
        self.b.events[0] = first
        self.b.config["description"] = "replacement"
        self.assertFalse(inspect(1)["verified"])
        self.b.config.pop("description")
        self.b.created = "2027-01-01T00:00:00Z"
        self.assertFalse(inspect(1)["verified"])
        self.b.created = "2026-01-01T00:00:00Z"
        self.assertTrue(inspect()["verified"])
        self.b.events.append(event(4))
        self.assertFalse(inspect(1)["verified"])
        self.b.events.clear()
        self.assertFalse(inspect(1)["verified"])
        self.assertEqual(before, (self.a.probes, len(self.a.connect), len(self.b.publishes)))

    def audit(self, digest, status=0):
        return report("audit", self.b.url, "--expect-sha256", digest, status=status)["verified"]

    def test_checkpoint_survives_a_server_upgrade_but_not_a_changed_setting(self):
        def running(version, level, **more):
            # The server puts its own version in every reply and lists each
            # setting it knows, including those left unset.
            meta = {"_nats.ver": version, "_nats.level": level, "_nats.req.level": "0", "team": "ops"}
            return dict(initial, metadata=meta, **more)

        initial = self.b.config
        self.b.config = running("2.15.3", "5")
        p = self.plan()
        self.apply(p["approval"])
        digest = p["standby_sha256"]
        self.assertTrue(self.audit(digest))
        self.b.config = running("2.16.0", "6", new_flag=False, new_limits={}, new_count=0)
        self.assertTrue(self.audit(digest))
        self.assertEqual(self.plan()["standby_sha256"], digest)
        for change in (dict(new_flag=True), dict(deny_delete=True), dict(duplicate_window=1)):
            self.b.config = running("2.16.0", "6", **change)
            with self.subTest(change=change):
                self.assertFalse(self.audit(digest, 1))
        for field in ("team", "_nats.req.level"):
            self.b.config = running("2.16.0", "6")
            self.b.config["metadata"][field] = "2"
            with self.subTest(field=field):
                self.assertFalse(self.audit(digest, 1))

    def test_audit_accepts_a_checkpoint_saved_before_the_format_changed(self):
        self.b.config["metadata"] = {"_nats.ver": "2.15.3", "_nats.level": "5"}
        p = self.plan()
        self.apply(p["approval"])
        api = runpy.run_path(str(TOOL))
        with contextlib.ExitStack() as cleanup:
            limits = SimpleNamespace(
                allow_plaintext=True, tls_first=False, timeout=5, max_messages=9, max_bytes=999
            )
            endpoint = api["Endpoint"](self.b.url, "b", limits, None)
            digests = api["Snapshot"](api["Client"](endpoint, cleanup)).digests
        # The recipe used by earlier copies, with the configuration as received.
        saved = ["natsduet-standby-v1", self.b.url, self.b.created, self.b.config, digests]
        saved = api["approval"](saved)
        self.assertNotEqual(saved, p["standby_sha256"])
        self.assertTrue(self.audit(saved))
        self.b.config["description"] = "changed"
        self.assertFalse(self.audit(saved, 1))

    def test_target_without_acknowledgements_is_refused_before_any_publish(self):
        self.b.config["no_ack"] = True
        with self.assertRaisesRegex(RuntimeError, "no_ack"):
            self.plan()
        self.apply("0" * 64, 1)
        self.assertEqual(self.b.publishes, [])
        # Reading a complete copy does not depend on acknowledgements.
        self.b.events = self.a.events[:]
        self.assertTrue(report("check", *self.args)["healthy"])
        self.assertTrue(self.audit(self.plan()["standby_sha256"]))

    def test_audit_refuses_consumers_gaps_and_a_different_instance(self):
        p = self.plan()
        self.apply(p["approval"])
        digest = p["standby_sha256"]
        self.b.overrides = dict(consumer_count=1)
        self.assertEqual(command("audit", self.b.url, "--expect-sha256", digest, status=1), "")
        self.b.overrides = dict(num_deleted=1)
        self.assertEqual(command("audit", self.b.url, "--expect-sha256", digest, status=1), "")
        other = start_peer(self.addCleanup)
        other.events = self.b.events[:]
        self.assertFalse(report("audit", other.url, "--expect-sha256", digest, status=1)["verified"])
        for invalid in ("", "a" * 63, "a" * 65, "x" * 64):
            command("audit", self.b.url, "--expect-sha256", invalid, status=2)

    def test_pair_equality_can_hide_deleted_messages(self):
        p = self.plan()
        self.b.events = [event(1)]
        self.assertNotIn("standby_sha256", self.plan(1))
        self.a.events.clear()
        self.b.events.clear()
        command("verify", *self.args)
        self.assertFalse(
            report("audit", self.b.url, "--expect-sha256", p["standby_sha256"], status=1)["verified"]
        )
