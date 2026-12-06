"""One local operator pairs from a trusted terminal. All authority stays server-side."""

import hashlib
import re
import secrets
import sqlite3
import time
from collections import deque
from collections.abc import Callable
from threading import Lock
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .config import Settings
from .errors import ApiError
from .repository import connection

SESSION = "/api/v1/session"
COOKIE_NAMES = ("__Host-opspilot", "opspilot_loopback")
router = APIRouter()


def unauthorized() -> ApiError:
    return ApiError(401, "unauthenticated", "Valid operator authentication required.")


def forbidden() -> ApiError:
    return ApiError(403, "forbidden", "Browser security policy rejected the request.")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Browser:
    def __init__(
        self, settings: Settings, clock: Callable[[], float] = time.time
    ) -> None:
        self.settings, self.clock = settings, clock
        self.attempts: deque[float] = deque(maxlen=16)
        self.lock = Lock()
        self.secure = settings.browser_mode == "https"
        self.cookie = COOKIE_NAMES[0 if self.secure else 1]
        self.enabled = settings.browser_mode != "off"
        origin = urlsplit(settings.origin)
        self.host = origin.netloc
        if self.enabled and (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", settings.operator)
            or not origin.hostname
            or origin.username is not None
            or origin.password is not None
            or settings.origin != f"{origin.scheme}://{origin.netloc}"
            or not (
                (self.secure and origin.scheme == "https")
                or (
                    settings.browser_mode == "loopback"
                    and origin.scheme == "http"
                    and origin.hostname in ("127.0.0.1", "::1")
                )
            )
        ):
            raise ValueError("Invalid browser origin, mode or operator mapping")

    def issue(self) -> str:
        if not self.enabled:
            raise RuntimeError("Configure browser mode before pairing")
        code = secrets.token_urlsafe(32)
        with connection(self.settings.db_path) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO browser_pairings VALUES(1,?,?,?,0)",
                (digest(code), self.settings.operator, self.clock() + 300),
            )
        return code

    def consume(self, code: str) -> tuple[str, str]:
        # One operator and one worker. A global window avoids attacker-controlled
        # IP buckets; the per-code failure count below also survives restart.
        with self.lock:
            now = self.clock()
            while self.attempts and self.attempts[0] <= now - 60:
                self.attempts.popleft()
            if len(self.attempts) == self.attempts.maxlen:
                raise ApiError(
                    429, "pairing_limited", "Wait before attempting to pair again."
                )
            self.attempts.append(now)
        with connection(self.settings.db_path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            row = db.execute(
                "SELECT digest,operator,expires,failures FROM browser_pairings"
            ).fetchone()
            if row and row[2] > now and row[3] < 8 and row[1] == self.settings.operator:
                if secrets.compare_digest(row[0], digest(code)):
                    sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                    db.execute("DELETE FROM browser_pairings")
                    db.execute("DELETE FROM browser_sessions")
                    db.execute(
                        "INSERT INTO browser_sessions VALUES(?,?,?,?,?)",
                        (digest(sid), row[1], csrf, now, now + 28800),
                    )
                    return sid, csrf
                db.execute("UPDATE browser_pairings SET failures=failures+1")
            elif row and row[3] >= 8 and row[2] > now:
                raise ApiError(
                    429,
                    "pairing_limited",
                    "Issue a new pairing code from the terminal.",
                )
        raise unauthorized()

    def validate(
        self, db: sqlite3.Connection, key: str, operator: str, *, touch: bool = False
    ) -> str:
        now = self.clock()
        row = db.execute(
            """SELECT csrf FROM browser_sessions WHERE digest=? AND operator=?
                         AND touched<=? AND touched>? AND expires>?""",
            (key, operator, now, now - 900, now),
        ).fetchone()
        if not row or operator != self.settings.operator:
            raise unauthorized()
        if touch:
            db.execute(
                "UPDATE browser_sessions SET touched=? WHERE digest=?", (now, key)
            )
        return row[0]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=128, strict=True)


def effective_expiry(db: sqlite3.Connection, key: str) -> float:
    row = db.execute(
        "SELECT min(touched+900,expires) FROM browser_sessions WHERE digest=?", (key,)
    ).fetchone()
    if row is None:
        raise unauthorized()
    return row[0]


@router.post(SESSION)
def login(body: Login, request: Request, response: Response) -> dict:
    browser = request.app.state.browser
    sid, csrf = browser.consume(body.code)
    response.set_cookie(
        browser.cookie,
        sid,
        max_age=28800,
        path="/",
        secure=browser.secure,
        httponly=True,
        samesite="strict",
    )
    with connection(browser.settings.db_path) as db:
        return {
            "operator": browser.settings.operator,
            "csrf": csrf,
            "expires_at": effective_expiry(db, digest(sid)),
        }


@router.get(SESSION)
def inspect(request: Request) -> dict:
    return {
        "operator": request.app.state.settings.operator,
        "csrf": request.state.csrf,
        "expires_at": request.state.expires_at,
    }


@router.delete(SESSION, status_code=204)
def logout(request: Request) -> Response:
    browser = request.app.state.browser
    with connection(browser.settings.db_path) as db, db:
        db.execute(
            "DELETE FROM browser_sessions WHERE digest=?", (request.state.session,)
        )
    response = Response(status_code=204)
    response.delete_cookie(
        browser.cookie,
        path="/",
        secure=browser.secure,
        httponly=True,
        samesite="strict",
    )
    return response


if __name__ == "__main__":
    # Never initialize or reconcile a running application's database from the pairing CLI.
    print(Browser(Settings.from_env()).issue())
