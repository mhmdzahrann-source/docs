"""Khayal trainee passes: a QR code worth N sessions, redeemed by the coach's scan."""

import base64
import binascii
import logging
import os
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from database import init_db
from routes import passes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Khayal trainee passes")
app.mount("/static", StaticFiles(directory="static"), name="static")

def _env(name: str, default: str = "") -> str:
    """Read a setting whatever the letter case it was saved with in Railway
    (e.g. Dashboard_password works as well as DASHBOARD_PASSWORD)."""

    if name in os.environ:
        return os.environ[name]
    for key, value in os.environ.items():
        if key.upper() == name:
            return value
    return default


DASHBOARD_USERNAME = _env("DASHBOARD_USERNAME", "admin")
DASHBOARD_PASSWORD = _env("DASHBOARD_PASSWORD")

# Trainees sign up (/join) and open their own pass (/p/<secret code>) without a password.
# Creating passes and scanning need the dashboard login.
PUBLIC_PREFIXES = ("/p/", "/join", "/health", "/static/")


def _credentials_ok(header: str | None) -> bool:
    if not header or not header.startswith("Basic "):
        return False
    try:
        username, _, password = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    return secrets.compare_digest(username.encode(), DASHBOARD_USERNAME.encode()) and secrets.compare_digest(
        password.encode(), DASHBOARD_PASSWORD.encode()
    )


@app.middleware("http")
async def require_dashboard_login(request: Request, call_next):
    if DASHBOARD_PASSWORD and not request.url.path.startswith(PUBLIC_PREFIXES):
        if not _credentials_ok(request.headers.get("Authorization")):
            return Response(
                "Login required",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Khayal", charset="UTF-8"'},
            )
    return await call_next(request)


app.include_router(passes.router)


@app.get("/")
def root():
    return RedirectResponse("/dashboard/overview")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.on_event("startup")
def on_startup():
    if not DASHBOARD_PASSWORD:
        logging.getLogger("main").warning("DASHBOARD_PASSWORD is not set: anyone can create passes and scan.")
    os.makedirs("data", exist_ok=True)
    init_db()
