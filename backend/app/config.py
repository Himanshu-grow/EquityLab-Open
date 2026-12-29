import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND / '.env', override=False)


@dataclass(frozen=True)
class Settings:
    production: bool
    database_url: str
    username: str
    password_hash: str
    origin: str
    seed_demo: bool


def get_settings():
    production = os.getenv('APP_ENV', 'development') == 'production'
    url = os.getenv('DATABASE_URL', '')
    if not url:
        path = Path(os.getenv('EQUITYLAB_DB', BACKEND / 'equitylab.sqlite3')).resolve()
        url = 'sqlite:///' + path.as_posix()
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    username = os.getenv('AUTH_USERNAME', 'owner').strip()
    password_hash = os.getenv('AUTH_PASSWORD_HASH', '')
    origin = (os.getenv('APP_ORIGIN') or os.getenv('RENDER_EXTERNAL_URL') or '').rstrip('/')
    if production:
        parts = urlsplit(origin)
        if not url.startswith(('postgresql://', 'postgresql+psycopg://')):
            raise RuntimeError('Production requires a PostgreSQL DATABASE_URL.')
        if parts.scheme != 'https' or not parts.netloc or parts.path or parts.query or parts.fragment:
            raise RuntimeError('Production requires an HTTPS APP_ORIGIN or RENDER_EXTERNAL_URL.')
    if not username or not password_hash.startswith('$argon2id$'):
        raise RuntimeError('Set AUTH_USERNAME and an Argon2id AUTH_PASSWORD_HASH before starting.')
    return Settings(production, url, username, password_hash, origin,
                    os.getenv('ENABLE_DEMO_DATA', 'false' if production else 'true').lower() == 'true')


def allowed_origins(settings):
    origins = {settings.origin} if settings.origin else set()
    if not settings.production:
        origins.update({'http://localhost:5173', 'http://127.0.0.1:5173',
                        'http://localhost:8000', 'http://127.0.0.1:8000'})
    return origins
