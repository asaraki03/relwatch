from relwatch.services.passwords import hash_password, verify_password


def test_hash_is_not_plain_text_and_verifies() -> None:
    hashed = hash_password("s3cret")
    assert "s3cret" not in hashed
    assert hashed.startswith("$argon2")
    assert verify_password(hashed, "s3cret")


def test_wrong_password_or_garbage_hash() -> None:
    hashed = hash_password("s3cret")
    assert not verify_password(hashed, "wrong")
    assert not verify_password("not-a-hash", "s3cret")


def test_same_password_gives_different_hashes() -> None:
    # Сіль генерується випадково, тож однакові паролі мають різні хеші.
    assert hash_password("x") != hash_password("x")
