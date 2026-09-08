"""Passwords and account tokens, with no database in the way."""

from backend.api import accounts


def test_a_password_verifies_against_its_own_hash():
    stored = accounts.hash_password("correct horse battery staple")
    assert accounts.verify_password("correct horse battery staple", stored)


def test_a_wrong_password_does_not():
    stored = accounts.hash_password("correct horse battery staple")
    assert not accounts.verify_password("Correct horse battery staple", stored)


def test_the_same_password_hashes_differently_every_time():
    # A shared salt would let one cracked hash read across every account.
    a = accounts.hash_password("hunter2")
    b = accounts.hash_password("hunter2")
    assert a != b


def test_the_plaintext_is_nowhere_in_the_stored_form():
    stored = accounts.hash_password("hunter2")
    assert "hunter2" not in stored


def test_a_corrupt_stored_form_is_refused_rather_than_raising():
    # A half-written row must read as "no", not as a 500.
    for junk in ["", "nonsense", "scrypt$only$four$parts", "bcrypt$1$2$3$4$5"]:
        assert not accounts.verify_password("hunter2", junk)


def test_a_minted_token_is_long_and_unique():
    a, b = accounts.mint_account_token(), accounts.mint_account_token()
    assert a != b
    assert a.startswith("tbl-")
    assert len(a) > 40
