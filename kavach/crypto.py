"""Crypto (stage 3): hides sensitive values before the prompt leaves Kavach,
and puts them back into the LLM's reply.

The flow for one request
------------------------
    prompt:  "Email priya@example.com about my refund"
    masked:  "Email [EMAIL_1] about my refund"         <- only this reaches the LLM
    reply:   "Here is a draft to [EMAIL_1]: ..."
    shown:   "Here is a draft to priya@example.com: ..."

1. mask() swaps each finding from the detection module for a token such as
   [EMAIL_1], and stores token -> real value in a Vault.
2. The LLM only ever sees the tokens.
3. unmask() swaps the tokens in the reply back for the real values.

Why tokens look like [EMAIL_1]
------------------------------
LLMs copy short, readable placeholders reliably, and the type tells the LLM
what kind of value is hidden, so its answer still makes sense. Numbering
restarts with every request, so the provider cannot link two requests about
the same person through their tokens.

Where the encryption comes in
-----------------------------
The vault keeps each real value encrypted with Fernet, from the
`cryptography` library. Fernet is AES-128 encryption plus an HMAC-SHA256
tag, so a changed ciphertext is rejected instead of decrypting to garbage.
Using a reviewed recipe avoids classic mistakes such as reusing an IV.

The key is generated randomly when Kavach starts and is kept only in memory.
That is enough because a vault lives for one request. It also means there is
no key file to protect, and a vault that gets printed or logged reveals
nothing. While everything stays inside one running process, the encryption is
defence in depth. It becomes essential once vaults are stored, for example to
support multi-turn chats.
"""
import re
from collections import Counter

from cryptography.fernet import Fernet

from kavach.detection import Finding

# A fresh random key every time Kavach starts; it is never written to disk.
_fernet = Fernet(Fernet.generate_key())

# Sent to the LLM as a system message whenever something was masked.
PLACEHOLDER_INSTRUCTION = (
    "Some private values in the user's message were replaced with placeholders "
    "such as [EMAIL_1] or [PHONE_1]. Treat each placeholder as the real value, and "
    "when you refer to it, copy the placeholder exactly as written."
)


def encrypt(value: str) -> str:
    """Encrypt text. Encrypting the same value twice gives different results (random IV)."""
    return _fernet.encrypt(value.encode()).decode()


def decrypt(ciphertext: str) -> str:
    """Decrypt what encrypt() produced. Raises cryptography.fernet.InvalidToken if altered."""
    return _fernet.decrypt(ciphertext.encode()).decode()


class Vault:
    """Remembers which token stands for which value; the values are stored encrypted."""

    def __init__(self) -> None:
        self._encrypted: dict[str, str] = {}

    def add(self, token: str, value: str) -> None:
        self._encrypted[token] = encrypt(value)

    def reveal(self, token: str) -> str:
        return decrypt(self._encrypted[token])

    @property
    def tokens(self) -> list[str]:
        return list(self._encrypted)

    def __len__(self) -> int:
        return len(self._encrypted)

    def __repr__(self) -> str:  # if a vault is ever printed or logged, show no values
        return f"Vault(tokens={self.tokens})"


def mask(text: str, findings: list[Finding]) -> tuple[str, Vault]:
    """Replace every finding with a token and return (masked text, vault).

    `findings` must come from detection.detect_sensitive(), which returns them
    sorted and non-overlapping. A value that appears twice gets the same token
    both times, so the LLM can tell it is the same thing.
    """
    vault = Vault()
    token_for: dict[tuple[str, str], str] = {}
    numbers: Counter[str] = Counter()
    pieces: list[str] = []
    position = 0

    for finding in findings:
        key = (finding.type, finding.value)
        if key not in token_for:
            token = _new_token(finding.type, numbers, text)
            token_for[key] = token
            vault.add(token, finding.value)
        pieces.append(text[position:finding.start])  # the text before this finding
        pieces.append(token_for[key])                 # the token instead of the value
        position = finding.end

    pieces.append(text[position:])  # the text after the last finding
    return "".join(pieces), vault


def unmask(text: str, vault: Vault) -> str:
    """Put the real values back in place of the tokens."""
    if not vault.tokens:
        return text
    any_token = re.compile("|".join(re.escape(token) for token in vault.tokens))
    # One pass over the text: a value just put back is never searched again,
    # even if it happens to look like a token itself.
    return any_token.sub(lambda match: vault.reveal(match.group()), text)


def _new_token(kind: str, numbers: Counter, text: str) -> str:
    """The next free token for this kind, skipping any the user already typed."""
    while True:
        numbers[kind] += 1
        token = f"[{kind}_{numbers[kind]}]"
        if token not in text:
            return token
