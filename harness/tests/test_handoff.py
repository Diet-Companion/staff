import base64
import json
import os
import stat
import tempfile
import unittest

from helpers import run_cli

import handoff
from common import HarnessError
from nacl.public import PrivateKey

RECORDS = [{"record_kind": "agent_run", "run_id": "100-1"}, {"record_kind": "verdict_update", "run_id": "100-1"}]


def keypair():
    key = PrivateKey.generate()
    return bytes(key), bytes(key.public_key)


def b64(raw):
    return base64.b64encode(raw).decode("ascii")


def key_file(public):
    path = os.path.join(tempfile.mkdtemp(), "handoff-public.txt")
    with open(path, "w") as fh:
        fh.write(f"# test key\n{b64(public)}\n")
    return path


class SealOpenTest(unittest.TestCase):
    def setUp(self):
        self.private, self.public = keypair()

    def test_round_trip(self):
        ciphertext, count = handoff.seal(RECORDS, self.public)
        self.assertEqual(count, 2)
        self.assertNotIn("agent_run", ciphertext)
        self.assertEqual(handoff.open_sealed(ciphertext, "2", self.private), RECORDS)
        self.assertEqual(handoff.open_sealed(*handoff.seal([], self.public), self.private), [])

    def test_count_mismatch_fails_closed(self):
        ciphertext, _ = handoff.seal(RECORDS, self.public)
        for count in ("1", "3", "", "two", "-1", "02", "10001"):
            with self.subTest(count=count), self.assertRaises(HarnessError) as ctx:
                handoff.open_sealed(ciphertext, count, self.private)
            self.assertEqual(ctx.exception.reason, "handoff_invalid")

    def test_tampered_or_foreign_ciphertext_fails_closed(self):
        ciphertext, _ = handoff.seal(RECORDS, self.public)
        raw = bytearray(base64.b64decode(ciphertext))
        raw[-5] ^= 0x01
        other_private, _ = keypair()
        for name, text, key in (("flipped byte", b64(bytes(raw)), self.private),
                                ("truncated", b64(bytes(raw[:20])), self.private),
                                ("wrong key", ciphertext, other_private),
                                ("not base64", ciphertext[:-4] + "!!!!", self.private),
                                ("empty", "", self.private),
                                ("over the cap", "A" * (handoff.MAX_CIPHERTEXT_CHARS + 4), self.private)):
            with self.subTest(name), self.assertRaises(HarnessError) as ctx:
                handoff.open_sealed(text, "2", key)
            self.assertEqual(ctx.exception.reason, "handoff_invalid")
            self.assertNotIn("100-1", str(ctx.exception))

    def test_strict_parse(self):
        ok = handoff.strict_parse(b'[{"a": 1}]')
        self.assertEqual(ok, [{"a": 1}])
        deep = "[" * (handoff.MAX_DEPTH + 1) + "]" * (handoff.MAX_DEPTH + 1)
        for name, text in (("duplicate key", b'[{"a": 1, "a": 2}]'), ("NaN", b'[{"a": NaN}]'),
                           ("not an array", b'{"a": 1}'), ("not JSON", b"[{"), ("not UTF-8", b'["\xff"]'),
                           ("too deep", deep.encode()), ("too large", b"[" + b" " * handoff.MAX_PLAINTEXT_BYTES + b"]")):
            with self.subTest(name), self.assertRaises(HarnessError) as ctx:
                handoff.strict_parse(text)
            self.assertEqual(ctx.exception.reason, "handoff_invalid")

    def test_seal_refuses_oversize_and_non_lists(self):
        with self.assertRaises(HarnessError) as ctx:
            handoff.seal([{"x": "a" * handoff.MAX_PLAINTEXT_BYTES}], self.public)
        self.assertEqual(ctx.exception.reason, "handoff_too_large")
        for bad in ({"record_kind": "agent_run"}, [{"cost": float("nan")}]):
            with self.assertRaises(HarnessError) as ctx:
                handoff.seal(bad, self.public)
            self.assertEqual(ctx.exception.reason, "handoff_invalid")

    def test_bounds_fit_the_output_limit(self):
        # A plaintext at the bound, sealed and base64-encoded, stays under the ciphertext cap.
        self.assertLess((handoff.MAX_PLAINTEXT_BYTES + 48 + 2) // 3 * 4, handoff.MAX_CIPHERTEXT_CHARS)
        self.assertLess(handoff.MAX_CIPHERTEXT_CHARS, 1_000_000)


class KeyTest(unittest.TestCase):
    def test_committed_key_is_a_real_key(self):
        # The human replaced the placeholder (staff #87): the committed key loads as 32 bytes.
        self.assertEqual(len(handoff.load_public_key()), 32)

    def test_placeholder_key_and_seal_refuses_it(self):
        d = tempfile.mkdtemp()
        pub = os.path.join(d, "pub.txt")
        with open(pub, "w") as fh:
            fh.write("# the hand-off public key\nPLACEHOLDER\n")
        with self.assertRaises(HarnessError) as ctx:
            handoff.load_public_key(pub)
        self.assertEqual(ctx.exception.reason, "handoff_key_missing")
        path = os.path.join(d, "records.json")
        with open(path, "w") as fh:
            json.dump(RECORDS, fh)
        out = os.path.join(d, "out")
        proc = run_cli("handoff.py", "seal", "--in", path, "--public-key", pub, "--github-output", out)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("handoff_key_missing", proc.stderr)
        self.assertFalse(os.path.exists(out))

    def test_bad_key_files(self):
        for name, text in (("two keys", "a\nb\n"), ("short", "AAAA\n"), ("empty", "# only a comment\n")):
            path = os.path.join(tempfile.mkdtemp(), "k.txt")
            with open(path, "w") as fh:
                fh.write(text)
            with self.subTest(name), self.assertRaises(HarnessError) as ctx:
                handoff.load_public_key(path)
            self.assertEqual(ctx.exception.reason, "handoff_key_missing")

    def test_keygen_writes_mode_600_and_prints_only_the_public_key(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "handoff-private.key")
        env = {"CI": "", "GITHUB_ACTIONS": ""}
        proc = run_cli("handoff.py", "keygen", "--private-key-out", path, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path) as fh:
            private = base64.b64decode(fh.read().strip())
        public = proc.stdout.strip()
        self.assertEqual(public, b64(bytes(PrivateKey(private).public_key)))
        self.assertNotIn(b64(private), proc.stdout + proc.stderr)
        # The printed key works as the committed file's key line, and seal/open round-trip.
        ciphertext, count = handoff.seal(RECORDS, handoff.load_public_key(key_file(base64.b64decode(public))))
        self.assertEqual(handoff.open_sealed(ciphertext, count, private), RECORDS)
        again = run_cli("handoff.py", "keygen", "--private-key-out", path, env=env)
        self.assertEqual(again.returncode, 2)  # never overwrites a key

    def test_keygen_refuses_ci(self):
        path = os.path.join(tempfile.mkdtemp(), "k")
        proc = run_cli("handoff.py", "keygen", "--private-key-out", path, env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(os.path.exists(path))


class CliTest(unittest.TestCase):
    def test_seal_writes_outputs_and_open_reads_env(self):
        private, public = keypair()
        d = tempfile.mkdtemp()
        path, out = os.path.join(d, "records.json"), os.path.join(d, "github-output")
        with open(path, "w") as fh:
            json.dump(RECORDS, fh)
        proc = run_cli("handoff.py", "seal", "--in", path, "--public-key", key_file(public), "--github-output", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("100-1", proc.stdout)
        with open(out) as fh:
            outputs = dict(line.rstrip("\n").split("=", 1) for line in fh)
        self.assertEqual(outputs["count"], "2")
        opened = os.path.join(d, "opened.json")
        env = {handoff.ENV_CIPHERTEXT: outputs["ciphertext"], handoff.ENV_COUNT: outputs["count"],
               handoff.ENV_PRIVATE_KEY: b64(private)}
        proc = run_cli("handoff.py", "open", "--out", opened, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "hand-off opened: 2 record(s)")
        self.assertEqual(stat.S_IMODE(os.stat(opened).st_mode), 0o600)
        with open(opened) as fh:
            self.assertEqual(json.load(fh), RECORDS)


if __name__ == "__main__":
    unittest.main()
