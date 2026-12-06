"""Encrypted record hand-off between a producing job and the `record` job (S-DEVOPS-059, S-DEVOPS-060).

A job output reaches the next job only through a step's script, `env:` or `with:`, and
the step log prints all three expanded (Assumptions item 25). So records never pass in
plain text: the producer seals a JSON array of records to the hand-off public key, which
ships in staff-core (keys/handoff-public.txt), and passes the ciphertext (base64) plus a
plain record count. Only the `record` level holds the private key. The ciphertext is safe
to print; the plaintext never is.

The box is a libsodium sealed box (X25519 + XSalsa20-Poly1305, PyNaCl `SealedBox`): only
the private key opens it, and any change to the ciphertext fails authentication.

`open` fails closed (handoff_invalid) on bad base64, failed decryption, a plaintext that is
not a strict JSON array (duplicate keys, NaN, depth or size over the bounds), or a record
count that differs from the producer's count.

CLI:
  handoff.py keygen --private-key-out PATH     the human, locally, never in CI: writes the
                                               private key (mode 600), prints the public key
  handoff.py seal --in records.json [--public-key F] [--github-output F]
                                               writes `ciphertext` and `count` to $GITHUB_OUTPUT
  handoff.py open --out records.json           the human, locally: reads the ciphertext from
                                               STAFF_HANDOFF_CIPHERTEXT, the count from
                                               STAFF_HANDOFF_COUNT and the private key from
                                               STAFF_HANDOFF_PRIVATE_KEY; prints only the count
"""
import argparse
import base64
import binascii
import json
import os
import re

from common import HarnessError, load_json, run_main

PUBLIC_KEY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys", "handoff-public.txt")
PLACEHOLDER = "PLACEHOLDER"
ENV_CIPHERTEXT = "STAFF_HANDOFF_CIPHERTEXT"
ENV_COUNT = "STAFF_HANDOFF_COUNT"
ENV_PRIVATE_KEY = "STAFF_HANDOFF_PRIVATE_KEY"

# GitHub Actions caps one job output at 1 MB (Assumptions item 25). Base64 ciphertext above this
# fails closed at the producer, so a hand-off is never cut silently (S-DEVOPS-060).
MAX_CIPHERTEXT_CHARS = 900_000
MAX_PLAINTEXT_BYTES = 660_000  # sealed and base64-encoded, this stays under MAX_CIPHERTEXT_CHARS
MAX_RECORDS = 10_000
MAX_DEPTH = 16
KEY_RE = re.compile(r"^[A-Za-z0-9+/]{43}=$")  # base64 of 32 bytes
COUNT_RE = re.compile(r"^(0|[1-9][0-9]{0,5})$")


def _nacl():
    try:
        from nacl.exceptions import CryptoError
        from nacl.public import PrivateKey, PublicKey, SealedBox
    except ImportError:
        raise HarnessError("handoff_key_missing", "PyNaCl is not installed (harness/requirements.txt)") from None
    return PrivateKey, PublicKey, SealedBox, CryptoError


def _key_bytes(text, what):
    text = (text or "").strip()
    if not KEY_RE.match(text):
        raise HarnessError("handoff_key_missing", f"{what} is not a base64 32-byte key")
    return base64.b64decode(text, validate=True)


def load_public_key(path=PUBLIC_KEY_PATH):
    """The committed public key. Fails closed while the file still holds the placeholder."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [ln.strip() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    except OSError:
        raise HarnessError("handoff_key_missing", f"cannot read {path}") from None
    if lines == [PLACEHOLDER]:
        raise HarnessError("handoff_key_missing",
                           f"{path} still holds the placeholder; the human runs `handoff.py keygen` and commits the key")
    if len(lines) != 1:
        raise HarnessError("handoff_key_missing", f"{path} must hold exactly one key line")
    return _key_bytes(lines[0], "the hand-off public key")


def seal(records, public_key):
    """(ciphertext base64, count) for a list of records. Fails closed over the output cap."""
    if not isinstance(records, list):
        raise HarnessError("handoff_invalid", "a hand-off is a JSON array of records")
    if len(records) > MAX_RECORDS:
        raise HarnessError("handoff_too_large", f"more than {MAX_RECORDS} records")
    _, PublicKey, SealedBox, _ = _nacl()
    try:
        plaintext = json.dumps(records, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                               allow_nan=False).encode("ascii")
    except (TypeError, ValueError):
        raise HarnessError("handoff_invalid", "the records are not plain JSON") from None
    if len(plaintext) > MAX_PLAINTEXT_BYTES:
        raise HarnessError("handoff_too_large", f"plaintext over {MAX_PLAINTEXT_BYTES} bytes")
    ciphertext = base64.b64encode(SealedBox(PublicKey(public_key)).encrypt(plaintext)).decode("ascii")
    if len(ciphertext) > MAX_CIPHERTEXT_CHARS:
        raise HarnessError("handoff_too_large", f"ciphertext over {MAX_CIPHERTEXT_CHARS} characters")
    return ciphertext, len(records)


# --- strict parsing -----------------------------------------------------------

def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise HarnessError("handoff_invalid", "duplicate key in the hand-off")
        out[key] = value
    return out


def _no_constant(_name):
    raise HarnessError("handoff_invalid", "NaN or Infinity in the hand-off")


def _depth_ok(node, limit):
    stack = [(node, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > limit:
            return False
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return True


def strict_parse(plaintext):
    """A JSON array of objects, or HarnessError(handoff_invalid). No duplicate keys, NaN or deep nesting."""
    if len(plaintext) > MAX_PLAINTEXT_BYTES:
        raise HarnessError("handoff_invalid", "plaintext over the size bound")
    try:
        text = plaintext.decode("utf-8")
        data = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise HarnessError("handoff_invalid", "the hand-off is not valid JSON") from None
    if not isinstance(data, list):
        raise HarnessError("handoff_invalid", "the hand-off is not a JSON array")
    if not _depth_ok(data, MAX_DEPTH):
        raise HarnessError("handoff_invalid", f"the hand-off nests deeper than {MAX_DEPTH}")
    return data


def parse_count(text):
    text = (text or "").strip()
    if not COUNT_RE.match(text) or int(text) > MAX_RECORDS:
        raise HarnessError("handoff_invalid", "the record count is not an integer from 0 to 10000")
    return int(text)


def open_sealed(ciphertext, count, private_key):
    """The records in a hand-off. `count` is the producer's plain count, as a string or int."""
    expected = parse_count(str(count))
    PrivateKey, _, SealedBox, CryptoError = _nacl()
    ciphertext = (ciphertext or "").strip()
    if not ciphertext or len(ciphertext) > MAX_CIPHERTEXT_CHARS:
        raise HarnessError("handoff_invalid", "ciphertext missing or over the size bound")
    try:
        raw = base64.b64decode(ciphertext, validate=True)
    except (binascii.Error, ValueError):
        raise HarnessError("handoff_invalid", "ciphertext is not base64") from None
    try:
        plaintext = SealedBox(PrivateKey(private_key)).decrypt(raw)
    except (CryptoError, ValueError, TypeError):
        raise HarnessError("handoff_invalid", "the hand-off does not decrypt") from None
    records = strict_parse(plaintext)
    if len(records) != expected:
        raise HarnessError("handoff_invalid", f"the hand-off holds {len(records)} records, its count says {expected}")
    return records


def private_key_from_env(environ=None):
    environ = os.environ if environ is None else environ
    return _key_bytes(environ.get(ENV_PRIVATE_KEY), ENV_PRIVATE_KEY)


def write_outputs(ciphertext, count, path):
    """Append the two outputs to $GITHUB_OUTPUT. Base64 has no newline, so one line each is safe."""
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"ciphertext={ciphertext}\ncount={count}\n")


def keygen(path):
    """Write a new private key to `path` (mode 600, never overwritten); return the public key."""
    PrivateKey, _, _, _ = _nacl()
    key = PrivateKey.generate()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise HarnessError("handoff_key_missing", f"{path} exists; refusing to overwrite a key") from None
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(base64.b64encode(bytes(key)).decode("ascii") + "\n")
    os.chmod(path, 0o600)
    return base64.b64encode(bytes(key.public_key)).decode("ascii")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="the human runs this locally; never in CI")
    k.add_argument("--private-key-out", required=True)
    s = sub.add_parser("seal")
    s.add_argument("--in", dest="path", required=True, help="a JSON array of records")
    s.add_argument("--public-key", default=PUBLIC_KEY_PATH)
    s.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    o = sub.add_parser("open")
    o.add_argument("--out", required=True, help="where to write the records (mode 600)")
    args = ap.parse_args()

    if args.cmd == "keygen":
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            raise HarnessError("handoff_key_missing", "keygen never runs in CI")
        print(keygen(args.private_key_out))
    elif args.cmd == "seal":
        ciphertext, count = seal(load_json(args.path, "handoff_invalid"), load_public_key(args.public_key))
        if not args.github_output:
            raise HarnessError("handoff_invalid", "no GITHUB_OUTPUT to write the hand-off to")
        write_outputs(ciphertext, count, args.github_output)
        print(f"hand-off sealed: {count} record(s), {len(ciphertext)} characters of ciphertext")
    else:
        records = open_sealed(os.environ.get(ENV_CIPHERTEXT), os.environ.get(ENV_COUNT), private_key_from_env())
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(records, fh, indent=2)
            fh.write("\n")
        print(f"hand-off opened: {len(records)} record(s)")


if __name__ == "__main__":
    run_main(main)
