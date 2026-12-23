"""Audit (stage 4): keeps a tamper-evident record of what the gateway did.

What gets recorded
------------------
One line per /chat request, in a JSON Lines file (one JSON object per line):

    {"time": "2026-12-23T14:05:09.123+00:00", "event": "chat",
     "provider": "api.groq.com", "model": "openai/gpt-oss-120b",
     "detected": {"EMAIL": 1}, "status": 200, "duration_ms": 812,
     "prev_hash": "9f2c...", "hash": "41ab..."}

That is metadata only: when, which provider, what *kinds* of data were
masked, and whether it worked. The prompt, the masked prompt, the reply and
the sensitive values are never stored. Even the masked prompt is left out,
because detection can miss things such as names. This is enforced in code:
record() refuses any field outside ALLOWED_FIELDS.

Why the hashes (tamper evidence)
--------------------------------
Each entry contains the SHA-256 hash of the entry before it, like links in
a chain (this is how a blockchain links blocks, minus everything else):

    entry 1: prev_hash = 000...0       hash = H(entry 1)
    entry 2: prev_hash = H(entry 1)    hash = H(entry 2)
    entry 3: prev_hash = H(entry 2)    hash = H(entry 3)

If someone edits, deletes or reorders an entry, its hash no longer matches
the next entry's prev_hash, and verify() reports exactly where.
Check a log with:  python -m kavach.audit

On Vercel the app's folder is read-only, so the entries are written to the
server's output instead (AUDIT_LOG_PATH=stdout) and appear in the project's
Logs tab. Each running copy of the server then starts its own chain.

Limits: someone who can rewrite the whole file can recompute every hash, and
cutting entries off the end is not detected. Stopping that needs a secret
key (an HMAC chain) or copying the latest hash somewhere safe.
"""
import hashlib
import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

GENESIS_HASH = "0" * 64  # the prev_hash of the very first entry

# The only fields an entry may contain. Nothing else can ever be logged by mistake.
ALLOWED_FIELDS = {"event", "provider", "model", "detected", "status", "duration_ms"}


class AuditError(Exception):
    """The log file exists but cannot be continued (for example, its last line is broken)."""


def _hash(entry: dict) -> str:
    """SHA-256 of the entry (without its own "hash" field), with keys in a fixed order."""
    body = {key: value for key, value in entry.items() if key != "hash"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


class AuditLog:
    """An append-only, hash-chained log file."""

    def __init__(self, path: str | Path):
        self.to_stdout = str(path) == "stdout"  # print entries instead of writing a file
        self.path = Path(path)
        self._last_hash: str | None = None  # read from the file on the first write
        self._lock = threading.Lock()       # two writes must never interleave

    def record(self, event: dict) -> dict:
        """Append one entry and return it."""
        unknown = set(event) - ALLOWED_FIELDS
        if unknown:
            raise ValueError(f"Not allowed in the audit log: {sorted(unknown)}")

        with self._lock:
            if self._last_hash is None:
                self._last_hash = self._read_last_hash()

            entry = {
                "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                **event,
                "prev_hash": self._last_hash,
            }
            entry["hash"] = _hash(entry)

            if self.to_stdout:
                print(json.dumps(entry), flush=True)
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(entry) + "\n")
            self._last_hash = entry["hash"]
            return entry

    def entries(self) -> list[dict]:
        if self.to_stdout or not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line]

    def _read_last_hash(self) -> str:
        """Continue the chain after a restart: the last entry's hash, or the genesis hash."""
        if self.to_stdout or not self.path.exists():
            return GENESIS_HASH
        lines = [line for line in self.path.read_text(encoding="utf-8").splitlines() if line]
        if not lines:
            return GENESIS_HASH
        try:
            return json.loads(lines[-1])["hash"]
        except (ValueError, KeyError, TypeError):
            raise AuditError(f"The last line of {self.path} is broken; run: python -m kavach.audit")


def verify(path: str | Path) -> tuple[bool, str]:
    """Check the whole chain. Returns (True, summary) or (False, where it breaks)."""
    path = Path(path)
    if not path.exists():
        return True, "No audit log yet."

    previous = GENESIS_HASH
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        try:
            entry = json.loads(line)
        except ValueError:
            return False, f"Line {number} is not valid JSON."
        if not isinstance(entry, dict):
            return False, f"Line {number} is not an audit entry."
        if entry.get("prev_hash") != previous:
            return False, f"Line {number} does not follow the line before it: an entry was removed, added or reordered."
        if entry.get("hash") != _hash(entry):
            return False, f"Line {number} was changed after it was written."
        previous = entry["hash"]

    return True, f"{len(lines)} entries, chain intact."


def main(argv: list[str] | None = None) -> int:
    """Command line:  python -m kavach.audit [path]   (exit code 0 = intact, 1 = broken)"""
    from kavach.config import audit_log_path

    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else audit_log_path()
    if path == "stdout":
        print("The audit log goes to the server's output (on Vercel: the Logs tab), not to a file.")
        return 0
    ok, message = verify(path)
    print(f"{path}: {message}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
