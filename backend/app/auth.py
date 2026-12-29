import hashlib
import hmac
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request
from sqlalchemy import delete, insert, select, text

from . import database, schema
from .config import get_settings

hasher = PasswordHasher()
SESSION_SECONDS = 12 * 60 * 60
WINDOW_SECONDS = 15 * 60
MAX_FAILURES = 8


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def credential_hash(settings):
    return digest(settings.username + '\0' + settings.password_hash)


def cookie_name(settings):
    return '__Host-equitylab' if settings.production else 'equitylab_session'


def verify_login(username, password):
    settings = get_settings()
    now = int(time.time())
    with database.engine().begin() as db:
        # Serialize attempts across workers on PostgreSQL and SQLite.
        if db.dialect.name == 'postgresql':
            db.execute(text('SELECT pg_advisory_xact_lock(781234902)'))
        else:
            db.exec_driver_sql('BEGIN IMMEDIATE')
        attempts = schema.login_attempts
        db.execute(delete(attempts).where(attempts.c.attempted_at <= now - WINDOW_SECONDS))
        count = len(db.execute(select(attempts.c.id)).all())
        if count >= MAX_FAILURES:
            return None, 429
        try:
            valid = hasher.verify(settings.password_hash, password)
        except (VerificationError, InvalidHashError):
            valid = False
        if not hmac.compare_digest(username.encode(), settings.username.encode()) or not valid:
            db.execute(insert(attempts).values(attempted_at=now))
            return None, 401
        db.execute(delete(attempts))
        db.execute(delete(schema.sessions).where(schema.sessions.c.expires_at <= now))
        token = secrets.token_urlsafe(32)
        db.execute(insert(schema.sessions).values(token_hash=digest(token),
                   credential_hash=credential_hash(settings), expires_at=now + SESSION_SECONDS))
        return token, 200


def require_user(request: Request):
    settings = get_settings()
    token = request.cookies.get(cookie_name(settings), '')
    if not token or len(token) > 128:
        raise HTTPException(401, 'Sign in to continue.')
    with database.engine().connect() as db:
        session = db.execute(select(schema.sessions).where(schema.sessions.c.token_hash == digest(token))).mappings().first()
    if (not session or session['expires_at'] <= int(time.time())
            or not hmac.compare_digest(session['credential_hash'], credential_hash(settings))):
        raise HTTPException(401, 'Sign in to continue.')
    return settings.username


def revoke_session(request):
    token = request.cookies.get(cookie_name(get_settings()), '')
    if token:
        with database.engine().begin() as db:
            db.execute(delete(schema.sessions).where(schema.sessions.c.token_hash == digest(token)))
