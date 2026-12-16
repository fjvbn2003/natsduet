"""Try a conflicting prefix and a partial replay against local JetStream fixtures."""

import argparse
from contextlib import ExitStack

from runtime import command, report
from test_stream import event, start_peer


def exercise():
    source = [event(1, b"paid"), event(2, b"packed"), event(3, b"sent")]
    with ExitStack() as stack:
        a, b = start_peer(stack.callback), start_peer(stack.callback)
        endpoints = a.url, b.url
        a.events = source.copy()
        b.events = [event(1, b"void")]
        refusal = report("plan", *endpoints, status=1)
        check = report("check", *endpoints, status=1)
        if not refusal["blocked"] or "approval" in refusal or "divergent_messages" not in check["reasons"]:
            raise RuntimeError("Expected a refusal for a different first message")
        if a.publishes or b.publishes:
            raise RuntimeError("A blocked plan must publish nothing")
        blocked = len(b.publishes)

    # Use a fresh pair, leaving the divergent stream untouched.
    with ExitStack() as stack:
        a, b = start_peer(stack.callback), start_peer(stack.callback)
        endpoints = a.url, b.url
        a.events = source.copy()
        b.events = [event(1, b"paid")]
        plan = report("plan", *endpoints)
        pending = plan["metrics"]["pending_messages"]
        if pending != 2 or plan["blocked"] or b.publishes:
            raise RuntimeError("Expected an intact prefix and two pending messages")
        command("apply", *endpoints, "--isolated", "--approve", plan["approval"])
        command("verify", *endpoints)
        fresh = report("plan", *endpoints)
        remaining = fresh["metrics"]["pending_messages"]
        if remaining or a.publishes or [row[1] for row in b.publishes] != [b"packed", b"sent"]:
            raise RuntimeError("Expected only the missing suffix on B")
        return blocked, len(b.publishes), len(b.events), remaining


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lang", choices=("en", "ko"), default="en")
    args = parser.parse_args()
    blocked, sent, total, remaining = exercise()
    if args.lang == "ko":
        print("로컬 JetStream 모의 서버에서 두 상황을 따로 시험했습니다.")
        print(f"첫 메시지가 다릅니다. 계획 거부, 발행 {blocked}건.")
        print(f"첫 메시지가 같습니다. 추가 발행 {sent}건, 검증 {total}건.")
        print(f"다시 계획을 세우니 남은 메시지가 {remaining}건입니다.")
    else:
        print("Two separate trials on local JetStream fixtures.")
        print(f"Different first message. Plan blocked, {blocked} published.")
        print(f"Matching first message. Published {sent} more, verified {total}.")
        print(f"A fresh plan found {remaining} messages pending.")


if __name__ == "__main__":
    main()
