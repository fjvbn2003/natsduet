# Changelog

All notable changes to natsduet are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version
numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
While the version is 0.x, any release may change commands, options or output.

## [Unreleased]

- Replay messages that were published with `Nats-Expected-Last-Subject-Sequence`,
  `Nats-Expected-Last-Subject-Sequence-Subject` or `Nats-Expected-Last-Msg-Id`.
  One such message used to stop `plan`, `verify` and `check` for the whole stream.
  These headers applied when A accepted the message. They are left out on B and
  out of the comparison, like the two preconditions that were already replaced.
  Approvals and saved `standby_sha256` values of other streams are unchanged.
- Errors about a message start with its sequence number. An unsupported header is
  named, and a repeated `Nats-Msg-Id` gives both sequence numbers. `check` still
  reports only `source_invalid` or `target_invalid`.
- `audit` no longer fails on unchanged data after an upgrade of the NATS server
  on B. `standby_sha256` now leaves out the `_nats.ver` and `_nats.level` entries
  that the running server adds to every reply, and settings that are unset.
  **The value changes.** `audit` still accepts values saved by earlier copies,
  but those match only until B runs another NATS version. Before that upgrade,
  run `plan` with the new natsduet, check the pair and save the new value.
  `approval` changes too, so review pending plans again.
- Refuse a replay when the target stream has `no_ack` enabled. `plan` used to
  approve it, and `apply` then published one message and waited until `--timeout`.
- `tests/demo.py` runs a short local example with synthetic data, in English
  or Korean. The offline tests check its command and output against both READMEs.
- `make compare` runs approved replay beside a JetStream mirror after a source
  deletion. The observations are in [tests/mirror.json](tests/mirror.json).

## 0.2.0 (2026-12-15)

- Add `audit`, which checks the standby stream alone against a saved
  checkpoint, without reaching the source.
- `plan` reports that checkpoint as `standby_sha256`. It binds the target URL,
  stream creation time, stream configuration and ordered message digests.

## 0.1.0 (2026-12-15)

- `plan`, `apply`, `verify` and `check` for a one-way, contiguous JetStream
  replay between two independent servers.

Versions 0.1.0 and 0.2.0 were set in the source on these dates. Neither
has a Git tag. `natsduet --version` reports the version of a checkout.
