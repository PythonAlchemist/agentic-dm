"""Fixtures shared across `tests/test_api/`."""

import pytest

from backend.api import auth


@pytest.fixture(autouse=True)
def _accounts_do_not_leak_between_tests(monkeypatch):
    """Reset the account cache before every test in this directory.

    `auth._ACCOUNTS_EXIST` IS A MODULE GLOBAL, SET BY ANY TEST THAT REGISTERS
    AN ACCOUNT -- and once set, it stays set for the rest of the pytest
    process, not just the test that set it. Without this, `test_access.py`'s
    account tests running before `test_auth.py`'s `open_` fixture would leave
    the gate closed, and `test_no_tokens_means_no_gate` -- the tripwire
    proving every `/api` route refuses an anonymous caller when nothing is
    configured -- would fail depending on run order alone. A flaky security
    tripwire is worse than the bug it exists to catch.
    """
    monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", False)
