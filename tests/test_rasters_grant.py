"""The token request uses the OAuth client when the file has one."""

from orbitrust import rasters


def test_client_credentials_win(tmp_path):
    path = tmp_path / "login"
    path.write_text("CDSE_CLIENT_ID=abc\nCDSE_CLIENT_SECRET='xyz'\nCDSE_USERNAME=u\n")
    assert rasters.grant(path) == {
        "grant_type": "client_credentials",
        "client_id": "abc",
        "client_secret": "xyz",
    }


def test_user_login_without_client(tmp_path):
    path = tmp_path / "login"
    path.write_text("# comment\nCDSE_USERNAME=u\nCDSE_PASSWORD=p\n")
    data = rasters.grant(path)
    assert data["grant_type"] == "password"
    assert data["client_id"] == "cdse-public"
    assert [data["username"], data["password"]] == ["u", "p"]
