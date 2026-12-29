from classco.modules.identity.security import hash_password, hash_token, new_token, verify_password


def test_argon2id_password_hash_is_not_plaintext() -> None:
    password = "correct horse battery staple"
    password_hash = hash_password(password)

    assert password_hash != password
    assert password_hash.startswith("$argon2id$")
    assert verify_password(password, password_hash)
    assert not verify_password("wrong password", password_hash)


def test_session_tokens_are_random_and_stored_as_one_way_hashes() -> None:
    token = new_token()

    assert len(token) >= 32
    assert hash_token(token) != token
    assert hash_token(token) == hash_token(token)
    assert hash_token(new_token()) != hash_token(token)
