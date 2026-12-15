"""Validate delivery by reading payloads, not just the last sequence."""

import unittest

from compare_mirror import receipt


class MirrorReceipt(unittest.TestCase):
    def test_strict_sequence_subject_and_bytes(self):
        valid = {"seq": 1, "subject": "orders.step", "data": "b25l"}
        receipt(valid, 1, b"one")
        for record in (
            dict(valid, seq=True),
            dict(valid, seq=2),
            dict(valid, subject="elsewhere"),
            dict(valid, data="b!25l"),
            dict(valid, data="dHdv"),
            {},
        ):
            with self.assertRaises(ValueError):
                receipt(record, 1, b"one")
