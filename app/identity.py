"""Who is asking. The browser holds a signed user id and nothing else.

Role and scope are looked up on the server for every request, so there is no field
a client could change to widen its own access.
"""
import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass

SECRET = (os.environ.get("SESSION_SECRET") or secrets.token_hex(32)).encode()


@dataclass(frozen=True)
class User:
    user_id: str
    name: str
    role: str
    scope_id: str | None

    @property
    def scope_label(self) -> str:
        return {"rep": f"accounts owned by {self.name}", "manager": f"the team of {self.name}",
                "executive": "the whole company"}[self.role]


class Directory:
    def __init__(self, connection):
        rows = connection.cursor().execute("select user_id, user_name, role, scope_id from dim_user order by user_id").fetchall()
        self.users = {r[0]: User(*r) for r in rows}

    def get(self, user_id: str) -> User | None:
        return self.users.get(user_id)


def _sign(user_id: str) -> str:
    return hmac.new(SECRET, user_id.encode(), hashlib.sha256).hexdigest()


def make_token(user: User) -> str:
    return f"{user.user_id}.{_sign(user.user_id)}"


def read_token(token: str | None, directory: Directory) -> User | None:
    user_id, _, signature = (token or "").partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(user_id).encode()):
        return None
    return directory.get(user_id)
