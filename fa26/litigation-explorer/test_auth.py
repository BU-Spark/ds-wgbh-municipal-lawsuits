import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth import BasicAuthMiddleware, basic_auth_credentials


def protected_app(credentials):
    application = FastAPI()
    application.add_middleware(BasicAuthMiddleware, credentials=credentials)

    @application.get("/")
    def home():
        return {"ok": True}

    return application


class BasicAuthTests(unittest.TestCase):
    def test_valid_credentials_allow_request(self):
        with TestClient(protected_app((b"spark", b"secret"))) as client:
            response = client.get("/", auth=("spark", "secret"))
        self.assertEqual(response.status_code, 200)

    def test_missing_and_invalid_credentials_are_challenged(self):
        with TestClient(protected_app((b"spark", b"secret"))) as client:
            missing = client.get("/")
            invalid = client.get("/", auth=("spark", "wrong"))
        for response in (missing, invalid):
            self.assertEqual(response.status_code, 401)
            self.assertIn("Basic realm=", response.headers["www-authenticate"])
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_authentication_is_disabled_when_both_variables_are_unset(self):
        with patch.dict(os.environ, {}, clear=True):
            credentials = basic_auth_credentials()
        with TestClient(protected_app(credentials)) as client:
            response = client.get("/")
        self.assertEqual(response.status_code, 200)

    def test_partial_configuration_is_rejected(self):
        with patch.dict(
            os.environ,
            {"BASIC_AUTH_USERNAME": "spark", "BASIC_AUTH_PASSWORD": ""},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "must both be set"):
                basic_auth_credentials()


if __name__ == "__main__":
    unittest.main()
