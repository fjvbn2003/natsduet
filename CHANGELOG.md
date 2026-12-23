# Changelog

All notable changes to natsduet are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version
numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
While the version is 0.x, any release may change commands, options or output.

## [Unreleased]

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
