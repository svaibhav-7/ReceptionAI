from app.core.security import hash_password, verify_password


def test_password_hash_round_trip():
    password = "A-strong-test-password"
    password_hash = hash_password(password)
    assert password_hash != password
    assert verify_password(password, password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_password_rejects_overlong_bcrypt_input():
    overlong = "x" * 73
    try:
        hash_password(overlong)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected an overlong password to be rejected")
