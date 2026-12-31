# natsduet

[한국어](README.ko.md) · [Illustrated drill](#two-mirrors-at-zero-lag) · [Try locally](#resume-a-three-message-replay) · [Interactive drill](https://fjvbn2003.github.io/duet-lab/tools.html?tool=natsduet) · [Wiki](https://github.com/fjvbn2003/natsduet/wiki) · [Contribute](CONTRIBUTING.md) · [Security](SECURITY.md) · [CI](https://github.com/fjvbn2003/natsduet/actions/workflows/ci.yml)

**Resume a small JetStream replay at the first missing sequence.**

An import stopped after message 82 of 100. Can you safely add the last 18?
Read both single-replica streams, compare the entire prefix, then review
an exact sequence range before publishing anything to the isolated
destination. A different message at 37 blocks the whole batch.

[bin/natsduet](bin/natsduet) is a single Python 3.9+ file for Linux and
macOS. It speaks the [NATS client protocol](https://docs.nats.io/reference/protocols/client)
and JetStream API directly. It has no background process or automatic promotion.

## Resume a three-message replay

On `main`, choose **Code → Download ZIP** and open the extracted `natsduet-main` directory. From a clone, use the root of the same branch.

Test the real client against two loopback JetStream fixtures at a time. Each trial starts a fresh pair. No container or account is needed.

```sh
python3 -B tests/demo.py
```

Expected output

```text
Two separate trials on local JetStream fixtures.
Different first message. Plan blocked, 0 published.
Matching first message. Published 2 more, verified 3.
A fresh plan found 0 messages pending.
```

A difference in the first message blocks the replay. Preserve the divergent stream. Only the second trial has a matching prefix.

[See the experiment and alternatives](https://fjvbn2003.github.io/duet-lab/cases/natsduet.html) · [Two-VM drill](tests/two-guest.json)

### Two mirrors at zero lag

[![The source has sequences 1, 3, 5 and 6. An existing mirror reports zero lag and still contains sequence 2.](docs/recovery.svg)](https://fjvbn2003.github.io/duet-lab/flow.html?tool=natsduet&lang=en&step=1)

The local example starts with three consecutive messages. Here we deleted 2 and 4 on A while the mirror was down. The existing mirror retained 2. A new one never saw it. Compare sequence numbers and payloads before restarting consumers.

[Interactive walkthrough](https://fjvbn2003.github.io/duet-lab/flow.html?tool=natsduet&lang=en&step=1) · [Watch the GIF](https://fjvbn2003.github.io/duet-lab/animations/natsduet.gif) · [Recovery checklist](https://github.com/fjvbn2003/duet-lab/wiki/Recovery-decisions)

## A continuous mirror or a reviewed replay?

Use a [JetStream mirror](https://docs.nats.io/nats-concepts/jetstream/source_and_mirror)
for a read-only stream that follows its source. Use natsduet for a bounded
append to an independent stream after inspecting the exact prefix.
A gap in A prevents the replay even if B already holds the missing message.

We put a local mirror next to ORDERS on server A and a separate ORDERS
stream on B. Both received the same first three messages. We then deleted
sequence 2 from A and published sequence 4. On NATS 2.15.3 we read back
each sequence, subject and payload below.

| Step | Local mirror on A | Independent stream on B |
| --- | --- | --- |
| Publish 1 and 2, no approval yet | 1, 2 | Empty |
| Approve 1 and 2, publish 3 | 1, 2, 3 | 1, 2 |
| Approve sequence 3 | 1, 2, 3 | 1, 2, 3 |
| Delete 2 at source, publish 4 | 1, 2, 3, 4 | 1, 2, 3 and `source_invalid` |

The local mirror had already received 2. This does not test a new mirror
starting after deletion, a cross-domain network failure or consumer state.
Run `make compare` on a disposable host.
[Source](tests/compare_mirror.py) · [Observed versions and results](tests/mirror.json).

## Try the interruption drill

```sh
make lint test
make integration
```

The first command uses local protocol fixtures. The second starts two
pinned NATS servers with JetStream on loopback using Docker or
`RUNTIME=podman`. It exercises partial replay, empty and binary events,
repeated headers, a stale plan, a competing publish, divergence and
a deleted sequence. [Two-host results on NATS 2.15.3](tests/two-guest.json).

## Review and replay

1. Freeze publishers on A and isolate B. Use two independent servers
   with existing file streams, one replica each, limits retention and
   identical, scoped subjects. B's stream must send acknowledgements, so
   leave `no_ack` off. Keep B free of other writers, consumers,
   ordinary subscribers, service handlers, subject mappings, bridges
   and exports. A replay publishes **live messages** to their original
   subjects. A subscriber could repeat a payment or a notification.
2. Supply `NATSDUET_A_TOKEN` or the pair `NATSDUET_A_USER` and
   `NATSDUET_A_PASSWORD` via the environment. Use `NATSDUET_B_` for B.
   Allow requests to `$JS.API.STREAM.INFO.<stream>` and
   `$JS.API.STREAM.MSG.GET.<stream>` with replies to `_INBOX.*`.
   Grant publish access to the selected subjects on B only at apply time.
3. Plan and compare the endpoints, SHA-256 values and sequence range.

```sh
a=tls://source.example.org:4222/ORDERS
b=tls://standby.example.org:4222/ORDERS
bin/natsduet plan "$a" "$b" --json
```

Copy the full reviewed hash into `REVIEWED_PLAN`. The hash binds the
snapshot, server identities, stream creation times and configuration.
It expires on change. Keep write credentials separately protected.
The required `--isolated` flag confirms you have checked the conditions
above. The CLI cannot detect ordinary subscribers, exports or mappings.

```sh
bin/natsduet apply "$a" "$b" --isolated --approve "$REVIEWED_PLAN"
bin/natsduet verify "$a" "$b"
bin/natsduet check "$a" "$b" --prometheus
```

Each publish includes the expected stream and last sequence. The tool
checks the acknowledgement, then rereads the destination. An interrupted
batch can leave a valid prefix. Stop, inspect both sides and review a
fresh plan. There is no blind retry, deletion or automatic traffic switch.

## Check a standby without the source

A deleted stream can be recreated under the same name. Two streams that
lose the same events can also agree. Version 0.2 adds `standby_sha256` to
unblocked plans. Store this hash with the exact B URL, sequence range,
business cutoff and time in a separate, protected log. Keep older
checkpoints. `approval` authorizes a particular replay. `standby_sha256`
describes B after a complete replay. Regenerate plans created with 0.1.

Run the audit after copying and again during recovery. Keep publishers and
consumers off B. You need only B's stream information and message read
permissions, even when A is unavailable.

```sh
bin/natsduet audit "$b" --expect-sha256 "$SAVED_STANDBY_SHA256" --json
```

The checkpoint binds B's URL, stream creation time, configuration and all
ordered messages. It uses the same sequence, subject, user header and
payload checks as `verify`. It excludes delivery state, server process ID,
NATS server version, generated publish conditions and original timestamps.
A configuration change or recreated stream needs a fresh review.

Values saved with an earlier copy of natsduet, including the one in the
v0.1.0-rc.2 offline kit, also cover the NATS version of B. `audit` still
accepts them, but reports a mismatch once B runs another NATS version.
Before upgrading NATS on B, run `plan` with the current natsduet, check that
the pair matches and save the new `standby_sha256`. If B is already upgraded,
do this while A is available. A setting that a newer NATS release turns on
by default still counts as a configuration change.

Require exit 0 and `verified: true`. A completed mismatch exits 1.
A gap, an active consumer, an unsupported policy or a failed read can
exit 1 without JSON. Invalid usage exits 2. Never reset the checkpoint
to silence a mismatch. Reconcile later acknowledgements and isolate A
before authorizing any subscriber or publisher.

In the [two-host trial](tests/two-guest.json), we stopped A's JetStream
service and verified a three-message archive over WireGuard. An extra
event in the live test stream failed its earlier checkpoint. A missing
middle sequence in the archive also prevented a successful audit.

The [Ubuntu run](tests/ubuntu/two-guest.json) caught a mismatch with **four
messages on each side** and `pending_messages` at zero. The check reported
`divergent_messages`. Counting messages alone would have missed it.

## What the comparison means

| Observation | Action |
| --- | --- |
| B exactly matches sequences 1 through N | Offer only later messages from A |
| B is ahead, differs, has a consumer or can evict data | Stop and investigate |
| Gaps, purges, non-default starting positions, mirrors or transforms | Refuse this replay |
| Matching content | No writes required |

- The digest covers sequence, subject, payload and ordered application
  headers. Unique `Nats-Msg-Id` values are carried over. Other reserved
  `Nats-*` fields and duplicate IDs are rejected, and the error gives the
  sequence number and the header name. Server timestamps, consumer progress,
  configuration and access policies are outside the copy.
- NATS stores the [publish preconditions](https://docs.nats.io/learn/jetstream/advanced-publishing)
  `Nats-Expected-Stream`, `Nats-Expected-Last-Sequence`,
  `Nats-Expected-Last-Subject-Sequence`,
  `Nats-Expected-Last-Subject-Sequence-Subject` and
  `Nats-Expected-Last-Msg-Id` with a message. They only decide whether A accepts
  the message, so they are not copied. B gets its own stream and last sequence
  condition. `verify`, `check` and `audit` ignore these five headers on both
  sides. A consumer receives the same subject, payload and other headers. If an
  application reads one of the five itself, it sees a different value or none on B.
- Use simple ASCII subjects rooted in a literal application namespace.
  Use independent default-domain JetStream accounts without routes
  between the two services. Keep an independent backup and check application
  invariants before an operator decides where to send traffic. A full
  scan is a sequence of observations. This cannot guarantee exactly-once
  downstream effects or a consistent point in time during concurrent writes.
- Each side defaults to 1,000 messages and 16 MiB of payload and header
  data in memory. Adjust `--max-messages`, `--max-bytes` and `--timeout`
  (300 seconds per command). Check destination capacity including the new
  headers. Use a purpose-built stream backup for large or truncated histories.
- Use `--ca-file` for custom PEM roots, `--tls-first` for TLS before INFO
  on both servers. Plain `nats://` outside literal loopback requires
  `--allow-plaintext` and is for isolated tests only.
- `check --json` and `check --prometheus` expose aggregate counts without
  subjects, payloads or credentials. Exit 0 means success, 1 means drift
  or a failed operation and 2 indicates invalid input.

Use `main` for the local example. The [v0.1.0-rc.2 offline kit](https://github.com/fjvbn2003/duet-lab/releases/tag/v0.1.0-rc.2) contains an earlier build of `natsduet`. Use the instructions inside that kit.

Two-node tools in the same series: [pgduet](https://github.com/fjvbn2003/pgduet) (PostgreSQL) · [mariaduet](https://github.com/fjvbn2003/mariaduet) (MariaDB) · [valkeyduet](https://github.com/fjvbn2003/valkeyduet) (Valkey) · [clickduet](https://github.com/fjvbn2003/clickduet) (ClickHouse) · [etcdduet](https://github.com/fjvbn2003/etcdduet) (etcd) · [weedduet](https://github.com/fjvbn2003/weedduet) (SeaweedFS) · [sqliteduet](https://github.com/fjvbn2003/sqliteduet) (SQLite) · [couchduet](https://github.com/fjvbn2003/couchduet) (CouchDB) · [s3duet](https://github.com/fjvbn2003/s3duet) (S3) · [ociduet](https://github.com/fjvbn2003/ociduet) (OCI images) · [gitduet](https://github.com/fjvbn2003/gitduet) (Git). [Duet Lab](https://github.com/fjvbn2003/duet-lab) compares them and ships the offline kit.

[Install and roll back](https://github.com/fjvbn2003/duet-lab/blob/main/docs/deployment.md) · [Report a problem or share a trial](https://github.com/fjvbn2003/natsduet/issues/new/choose) · [Branches](BRANCHING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)
