"""One source, its local JetStream mirror, and a reviewed replay to isolated B."""

import base64
import json
import time
from contextlib import ExitStack
from types import SimpleNamespace

from integration import api, settings
from runtime import IMAGE, command, instance, report


def receipt(row, seq, payload):
    if (
        type(row.get("seq")) is not int
        or row["seq"] != seq
        or row.get("subject") != "orders.step"
        or base64.b64decode(row.get("data", ""), validate=True) != payload
    ):
        raise ValueError("unexpected sequence, subject or body")


def caught_up(client, messages):
    for _ in range(100):
        state = client.api("INFO")["state"]
        if state["messages"] == state["last_seq"] == len(messages):
            for seq, expected in enumerate(messages, 1):
                receipt(client.api("MSG.GET", {"seq": seq})["message"], seq, expected)
            return
        time.sleep(0.1)
    raise RuntimeError("stream did not contain the expected messages")


def exercise(a, b):
    urls = ["nats://" + host + "/ORDERS" for host in (a, b)]
    args = [*urls, "--allow-plaintext"]
    config = SimpleNamespace(allow_plaintext=True, tls_first=False, timeout=6)
    with ExitStack() as stack:

        def node(url, side, stream, **extra):
            ep = api["Endpoint"](url, side, config, None)
            for _ in range(100):
                try:
                    client = api["Client"](ep, stack)
                    client.api(
                        "CREATE",
                        dict(name=stream, storage="file", num_replicas=1, retention="limits", **extra),
                    )
                    return client
                except (OSError, api["Refused"]):
                    time.sleep(0.1)
            raise RuntimeError("could not create a test stream")

        src = node(urls[0], "a", "ORDERS", subjects=["orders.>"])
        dst = node(urls[1], "b", "ORDERS", subjects=["orders.>"])
        # Keep this comparison about stream behavior. The mirror shares A,
        # not a DR site. B is independent and accepts no consumer traffic.
        mirror = node("nats://" + a + "/LOCAL", "a", "LOCAL", mirror={"name": "ORDERS"})
        assert src.identity == mirror.identity != dst.identity
        assert mirror.api("INFO")["config"]["mirror"]["name"] == "ORDERS"
        messages = [b"one", b"two", b"three", b"four"]
        for seq, body in enumerate(messages[:2], 1):
            ack = src.request("orders.step", body)
            assert ack["seq"] == seq and ack["stream"] == "ORDERS"
        caught_up(mirror, messages[:2])
        assert dst.api("INFO")["state"]["messages"] == 0
        pending = report("plan", *args)
        assert pending["first_pending"] == 1 and pending["last_pending"] == 2

        def apply(approval, status=0):
            command("apply", *args, "--isolated", "--approve", approval, status=status)

        apply(pending["approval"])
        caught_up(dst, messages[:2])
        assert src.request("orders.step", messages[2])["seq"] == 3
        caught_up(mirror, messages[:3])
        caught_up(dst, messages[:2])
        suffix = report("plan", *args)
        assert suffix["first_pending"] == suffix["last_pending"] == 3
        apply(suffix["approval"])
        caught_up(dst, messages[:3])
        command("verify", *args)
        assert src.api("MSG.DELETE", {"seq": 2})["success"]
        assert src.request("orders.step", messages[3])["seq"] == 4
        state = src.api("INFO")["state"]
        assert (state["messages"], state["last_seq"]) == (3, 4)
        caught_up(mirror, messages)
        problem = report("check", *args, status=1)
        assert problem["reasons"] == ["source_invalid"]
        command("plan", *args, status=1)
        apply(suffix["approval"], 1)
        caught_up(dst, messages[:3])
        return dict(
            schema=1,
            image=IMAGE,
            server=src.version,
            mirror_on_source_host=True,
            source_gap=2,
            source_last=4,
            mirror_verified=[1, 2, 3, 4],
            standby_verified=[1, 2, 3],
            before_first_approval=0,
            resumed_at=suffix["first_pending"],
            blocked_reason=problem["reasons"][0],
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not use optimized Python")
    with instance(*settings("", "a")) as a, instance(*settings("", "b")) as b:
        print(json.dumps(exercise(a, b), sort_keys=True, indent=2))
