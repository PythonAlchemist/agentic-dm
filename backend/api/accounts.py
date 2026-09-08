"""Who a person is, as distinct from what they may reach.

`auth.py` answers "may this credential read the books at all", and its answer
is a DM's key. This answers "which person is this", which is the question a
character sheet needs and a shared key cannot answer.

SCRYPT FROM THE STDLIB, NOT A NEW DEPENDENCY. The alternative is argon2-cffi,
which is better in the abstract and not better enough to add a wheel to a
project whose whole password surface is one login form for a table of nine.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

#: Deliberately slow. n=2^14 is ~50ms on the deployment's hardware, which is
#: nothing on a login and a great deal across a stolen table of hashes.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
_DKLEN = 32
_SALT_BYTES = 16


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """The stored form. `salt` is a seam for tests, never for callers.

    SELF-DESCRIBING, so the parameters travel with the hash. Raising the work
    factor later must not invalidate every existing row -- `verify_password`
    reads n, r and p back out of the string it is checking against.
    """
    salt = salt if salt is not None else os.urandom(_SALT_BYTES)
    dk = hashlib.scrypt(
        password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=_DKLEN
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Whether this password produced that stored form.

    ANY MALFORMED STORED VALUE IS A NO, not an exception. A half-written row
    or a hash from a scheme we no longer use must read as a failed login, so
    the failure surfaces as "wrong password" rather than as a 500 that tells a
    stranger something about the shape of the database.
    """
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    _, n, r, p, salt_hex, dk_hex = parts
    try:
        dk = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(dk_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk.hex(), dk_hex)


def mint_account_token() -> str:
    """A session credential for one account, printed once and stored hashed.

    A DIFFERENT PREFIX FROM `auth.mint_token`, whose `dm-` says what it is.
    Two credential kinds reach `identify()` and a support conversation about
    "my key stopped working" goes better when the key says which kind it is.
    """
    return f"tbl-{secrets.token_urlsafe(32)}"
