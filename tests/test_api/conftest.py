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

    `_PRIMED` IS RESET ALONGSIDE IT, AND FOR THE SAME REASON. `gated()` reprimes
    itself from the graph whenever `_PRIMED` is `False`, which is exactly what
    lets a boot race against Neo4j heal once the graph answers -- but it means
    an unprimed flag left over from a previous test would make THIS test's
    `gated()` call perform a real read against the test database and overwrite
    whatever `_ACCOUNTS_EXIST` this test just set, independent of run order.
    Pinning `_PRIMED` to `True` here says "the cache is already known good" so
    tests that set `_ACCOUNTS_EXIST` by hand are trusted rather than raced by
    a live query. A test of the priming/retry behaviour itself overrides this
    back to `False` on purpose -- see `test_access.py`.
    """
    monkeypatch.setattr(auth, "_ACCOUNTS_EXIST", False)
    monkeypatch.setattr(auth, "_PRIMED", True)
