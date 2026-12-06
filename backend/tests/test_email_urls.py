from app.modules.email.urls import credential, redirect_uri, settings_url


def test_redirect_uris_use_base_url():
    assert redirect_uri("gmail", "http://localhost") == "http://localhost/api/v1/email/callback/gmail"
    assert redirect_uri("outlook", "http://localhost") == "http://localhost/api/v1/email/callback/outlook"
    assert settings_url("http://localhost", "setup") == "http://localhost/settings?email=setup"


def test_credential_strips_quotes_and_space():
    assert credential(' "abc" ') == "abc"
    assert credential("'xyz'") == "xyz"
    assert credential(" plain ") == "plain"
