"""Development-only identity: the server maps an opaque cookie to a seeded customer.

This is not authentication (anyone at the local UI can pick a demo customer); Step 07 replaces it.
What it does establish: the customer ID always comes from server state, never from the model or request body.
"""

import os
import secrets
from dataclasses import dataclass

COOKIE = "dev_session"
MAX_SESSIONS = 100


@dataclass(frozen=True)
class Customer:
    id: int
    handle: str
    display_name: str


def dev_identity_enabled() -> bool:
    return os.getenv("DEV_IDENTITY", "true").strip().lower() not in {"0", "false", "no", "off"}


class DevSessions:
    def __init__(self):
        self._sessions: dict[str, Customer] = {}

    def start(self, customer: Customer) -> str:
        if len(self._sessions) >= MAX_SESSIONS:
            self._sessions.pop(next(iter(self._sessions)))
        token = secrets.token_urlsafe(32)
        self._sessions[token] = customer
        return token

    def get(self, token: str | None) -> Customer | None:
        return self._sessions.get(token) if token else None

    def end(self, token: str | None) -> None:
        if token:
            self._sessions.pop(token, None)
