"""Test ordered, conditional replay against two independent JetStream servers."""

import base64
import contextlib
import json
import runpy
import secrets
import time
from types import SimpleNamespace

from runtime import TOOL, command, instance, report

api = runpy.run_path(str(TOOL))


def settings(seed, side):
    return [], ["-js", "-sd", "/tmp/trial"], {}


def exercise(a, b, seed, *, stop_source=None):
    with contextlib.ExitStack() as cleanup:
        urls = ["nats://" + host + "/ORDERS" for host in (a, b)]
        args = [*urls, "--allow-plaintext"]
        config = SimpleNamespace(allow_plaintext=True, tls_first=False, timeout=6)

        def connect(raw, side, **extra):
            endpoint = api["Endpoint"](raw, side, config, None)
            for _ in range(100):
                try:
                    client = api["Client"](endpoint, cleanup)
                    client.api(
                        "CREATE",
                        {
                            "name": endpoint.stream,
                            "subjects": [endpoint.stream.lower() + ".>"],
                            "storage": "file",
                            "num_replicas": 1,
                            "retention": "limits",
                            **extra,
                        },
                    )
                    return client
                except (OSError, api["Refused"]):
                    time.sleep(0.2)
            raise RuntimeError("JetStream unavailable")

        src, dst = (connect(url, side) for url, side in zip(urls, "ab"))
        messages = [
            ("orders.created", b"", b""),
            (
                "orders.updated",
                bytes(range(256)) * 97,
                b"NATS/1.0\r\nX-Trace: first\r\nX-Trace: second\r\nNats-Msg-Id: unique-2\r\n\r\n",
            ),
            ("orders.state.final", seed.encode(), b"NATS/1.0\r\nX-Event: ship\r\n\r\n"),
        ]

        def plan(status=0):
            return report("plan", *args, status=status)

        def apply(p, status=0):
            command("apply", *args, "--isolated", "--approve", p["approval"], status=status)

        assert plan()["first_pending"] is None
        for message in messages[:2]:
            src.request(*message)
        stale = plan()
        assert stale["last_pending"] == 2
        src.request(*messages[2])
        apply(stale, 1)
        assert dst.api("INFO")["state"]["messages"] == 0
        dst.request(*messages[0])
        pending = plan()
        assert pending["first_pending"] == 2 and pending["last_pending"] == 3
        assert report("check", *args, status=1)["reasons"] == ["pending_messages"]
        apply(pending)
        apply(pending, 1)
        for seq, (subject, payload, headers) in enumerate(messages, 1):
            msg = dst.api("MSG.GET", dict(seq=seq))["message"]
            assert msg["subject"] == subject and msg["seq"] == seq
            assert base64.b64decode(msg.get("data", "")) == payload
            actual = base64.b64decode(msg.get("hdrs", ""))
            if headers:
                assert actual.startswith(headers[:-2])
                assert b"Nats-Expected-Last-Sequence: " + str(seq - 1).encode() + b"\r\n" in actual
        try:
            dst.request("orders.stale", b"must fail", api["publish_headers"]("ORDERS", 1, []))
        except api["Refused"]:
            pass
        else:
            raise AssertionError("the target accepted an out-of-date publish condition")
        assert dst.api("INFO")["state"]["messages"] == len(messages)
        command("verify", *args)
        verified = report("check", *args)
        assert verified["healthy"]
        current = plan()
        assert current["source_sha256"] == current["target_sha256"]
        apply(current)
        assert pending["standby_sha256"] == current["standby_sha256"]
        dst.request("orders.local", b"preserve")
        assert plan(1)["reason"] == "target_ahead"
        src.request("orders.local", b"different")
        rejected = plan(1)
        assert rejected["blocked"] and "approval" not in rejected
        apply(current, 1)
        assert base64.b64decode(dst.api("MSG.GET", dict(seq=4))["message"]["data"]) == b"preserve"
        mismatch = report("check", *args, status=1)
        assert mismatch["reasons"] == ["divergent_messages"]
        assert src.api("MSG.DELETE", dict(seq=2))["success"]
        gap = report("check", *args, status=1)
        assert gap["reasons"] == ["source_invalid"]
        command("plan", *args, status=1)
        assert "standby_sha256" not in rejected
        # A second stream on these two servers holds a verified reference.
        archive = ["nats://" + host + "/ARCHIVE" for host in (a, b)]
        source, target = (connect(url, side) for url, side in zip(archive, "ab"))
        for subject, data, headers in messages:
            source.request(subject.replace("orders.", "archive."), data, headers)
        reviewed = report("plan", *archive, "--allow-plaintext")
        command("apply", *archive, "--allow-plaintext", "--isolated", "--approve", reviewed["approval"])
        # Without acknowledgements a replay cannot be confirmed.
        silent = ["nats://" + host + "/SILENT" for host in (a, b)]
        unheard = connect(silent[0], "a"), connect(silent[1], "b", no_ack=True)
        unheard[0].request("silent.one", b"1")
        command("plan", *silent, "--allow-plaintext", status=1)
        assert unheard[1].api("INFO")["state"]["messages"] == 0
        # A client that updates a subject only if nobody else did leaves its condition in A.
        guarded = ["nats://" + host + "/GUARDED" for host in (a, b)]
        first, second = (connect(url, side) for url, side in zip(guarded, "ab"))
        condition = (
            b"NATS/1.0\r\nX-Event: update\r\nNats-Expected-Last-Msg-Id: one\r\n"
            b"Nats-Expected-Last-Subject-Sequence: 1\r\n"
            b"Nats-Expected-Last-Subject-Sequence-Subject: guarded.item\r\n\r\n"
        )
        first.request("guarded.item", b"1", b"NATS/1.0\r\nNats-Msg-Id: one\r\n\r\n")
        first.request("guarded.item", b"2", condition)
        try:
            first.request("guarded.item", b"3", condition)
        except api["Refused"]:
            pass
        else:
            raise AssertionError("the source did not enforce the condition")
        update = report("plan", *guarded, "--allow-plaintext")
        command("apply", *guarded, "--allow-plaintext", "--isolated", "--approve", update["approval"])
        command("verify", *guarded, "--allow-plaintext")
        assert report("check", *guarded, "--allow-plaintext")["healthy"]
        stored = [
            base64.b64decode(x.api("MSG.GET", dict(seq=2))["message"]["hdrs"]) for x in (first, second)
        ]
        assert stored[0] == condition
        assert stored[1] == api["publish_headers"]("GUARDED", 2, [b"X-Event: update"])
        if stop_source:
            stop_source()

        def audit(url, p, status=0):
            return report(
                "audit", url, "--allow-plaintext", "--expect-sha256", p["standby_sha256"], status=status
            )

        assert not audit(urls[1], current, 1)["verified"]
        receipt = audit(archive[1], reviewed)
        assert receipt["verified"] and receipt["metrics"]["messages"] == len(messages)
        assert target.api("MSG.DELETE", dict(seq=2))["success"]
        assert not command(
            "audit",
            archive[1],
            "--allow-plaintext",
            "--expect-sha256",
            reviewed["standby_sha256"],
            status=1,
        )
        return dict(
            source_stopped=bool(stop_source),
            audit_without_source=receipt,
            extra_message_rejected=True,
            standby_gap_rejected=True,
            target_without_acknowledgements_rejected=True,
            publish_preconditions_not_carried_over=True,
            verified=verified,
            divergent=mismatch,
            deleted_sequence=gap,
            server_versions=[src.version, dst.version],
            stale_plan_no_writes=True,
            expected_sequence_enforced=True,
            preserved_repeated_headers=True,
            preserved_existing_prefix=True,
            target_ahead_blocked=True,
            restart_sequence=2,
            verified_empty_and_binary_payloads=True,
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("do not run with optimized Python")
    seed = secrets.token_hex(24)
    with instance(*settings(seed, "b")) as b, contextlib.ExitStack() as source:
        a = source.enter_context(instance(*settings(seed, "a")))
        print(json.dumps(exercise(a, b, seed, stop_source=source.close), sort_keys=True))
