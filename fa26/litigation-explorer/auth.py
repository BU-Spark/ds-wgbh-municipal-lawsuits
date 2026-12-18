import base64
import binascii
import os
import secrets

from fastapi.responses import PlainTextResponse


def basic_auth_credentials():
    username = os.environ.get("BASIC_AUTH_USERNAME", "")
    password = os.environ.get("BASIC_AUTH_PASSWORD", "")
    if bool(username) != bool(password):
        raise RuntimeError(
            "BASIC_AUTH_USERNAME and BASIC_AUTH_PASSWORD must both be set or both be unset"
        )
    if ":" in username:
        raise RuntimeError("BASIC_AUTH_USERNAME cannot contain a colon")
    return (username.encode(), password.encode()) if username else None


class BasicAuthMiddleware:
    def __init__(self, application, credentials):
        self.application = application
        self.credentials = credentials

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or self.credentials is None:
            await self.application(scope, receive, send)
            return

        supplied = None
        for name, value in scope["headers"]:
            if name.lower() == b"authorization":
                supplied = value
                break
        valid = False
        if supplied:
            scheme, separator, encoded = supplied.partition(b" ")
            if separator and scheme.lower() == b"basic":
                try:
                    decoded = base64.b64decode(encoded.strip(), validate=True)
                    username, separator, password = decoded.partition(b":")
                    username_valid = secrets.compare_digest(
                        username, self.credentials[0]
                    )
                    password_valid = secrets.compare_digest(
                        password, self.credentials[1]
                    )
                    valid = bool(separator) and username_valid and password_valid
                except (binascii.Error, ValueError):
                    pass
        if valid:
            await self.application(scope, receive, send)
            return

        response = PlainTextResponse(
            "Authentication required",
            status_code=401,
            headers={
                "WWW-Authenticate": 'Basic realm="Municipal Litigation Explorer", charset="UTF-8"',
                "Cache-Control": "no-store",
            },
        )
        await response(scope, receive, send)
