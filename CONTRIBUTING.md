# Contributing to natsduet

[한국어](CONTRIBUTING.ko.md) · [Branches and releases](BRANCHING.md) · [Security](SECURITY.md)

There are no pending messages. Is it safe to start consumers on B?
Read [message four](https://fjvbn2003.github.io/duet-lab/cases/natsduet.html#ubuntu)
on both servers before you decide.

## Which message should replay start with?

Run the [stream tests](tests/test_stream.py) with Python 3.9+ on Linux or
macOS. They run without a NATS server.

```sh
python3 -B -m unittest discover -s tests -p test_stream.py -k test_divergent_prefix -k test_repeated_headers
```

If an earlier message differs or B is ahead, the list of `publishes`
must stay empty. For a valid prefix, check that the copy retains repeated
header values and the message ID.

## Read sequence 4 in JetStream

The [runtime helper](tests/runtime.py) starts two local NATS servers on
temporary loopback ports. Docker may pull the pinned image on the first run.
For local Podman, replace `docker` with `podman`.

```sh
RUNTIME=docker make integration
```

Follow the [publish order](tests/integration.py). After three matching messages,
send `preserve` to B first. That produces `target_ahead`. Sending `different`
to A brings both counts to four while leaving different payloads.

Open `divergent` in the last JSON line. The metrics show `pending_messages`
at zero, yet `healthy` is `false` with reason `divergent_messages`.
The test republishes the three matching payloads on archive subjects. Check that
`audit_without_source.metrics.messages` is 3.

## Start with a small reproduction

1. Check the [issues](https://github.com/fjvbn2003/natsduet/issues) for related work.
   Include the command, versions, expected behavior and the smallest
   synthetic fixture that demonstrates the problem.
2. Fork the project and create a short-lived branch from current `main`.
3. For a bug, show the failing case before the fix and run the full checks
   after the change.
4. Open a focused pull request against `main`. Describe the risk to existing
   data, test output, compatibility and how an operator can roll back.
   Drafts are welcome for early feedback.

### Other local tests

```sh
make lint test
```

`tests/test_demo.py` runs the local example with an empty home directory and
checks what readers see in [English](README.md) and [Korean](README.ko.md).
If behavior changes, run `python3 -B tests/demo.py` and `python3 -B tests/demo.py --lang ko`.
Explain the new result in both guides. Keep real addresses and credentials out of examples.

## Safety and review

Keep exactly two service endpoints. A third host may observe a test.
A failed probe must never promote, replace, redirect or delete a writer.
Show both refused and successful operations when changing recovery behavior.
Cover a retry after interruption and preserve both originals on uncertainty.
Redact identifiers, secrets, local paths and private network details from
public output. Use [private reporting](SECURITY.md) for vulnerabilities.
