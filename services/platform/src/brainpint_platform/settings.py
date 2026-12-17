"""Django settings for the brainpint platform.

Every setting comes from environment variables (see `.env.example`), so
the same code runs locally, in Docker Compose, on Kubernetes and on AWS
Lambda. Outside production the defaults point at the Docker Compose
services, so tests and type checks need no `.env` file; production
refuses to start without its secrets.
"""

import os
from pathlib import Path

import dj_database_url
import django_stubs_ext
from django.core.exceptions import ImproperlyConfigured

# Lets classes such as ModelAdmin take a type at run time
# (`ModelAdmin[Venue]`), which mypy --strict asks for. Django itself
# only allows this on a few classes.
django_stubs_ext.monkeypatch()

BASE_DIR = Path(__file__).resolve().parent

ENVIRONMENTS = {"development", "test", "production"}


def env_bool(name: str, *, default: bool) -> bool:
    """Read a true or false environment variable.

    "1", "true", "yes" and "on" (in any case, with spaces around them)
    count as true; any other value counts as false.

    Args:
        name (str): The environment variable to read, for example
            "DJANGO_DEBUG".
        default (bool): The value to use when the variable is not set.

    Returns:
        bool: The variable's value, or `default` when it is not set.
    """
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, *, default: list[str]) -> list[str]:
    """Read a comma-separated environment variable as a list.

    Spaces around each item are removed and blank items are dropped,
    so "a, b,," gives ["a", "b"].

    Args:
        name (str): The environment variable to read, for example
            "DJANGO_ALLOWED_HOSTS".
        default (list[str]): The value to use when the variable is not
            set.

    Returns:
        list[str]: The items in the variable, or `default` when it is
            not set.
    """
    value = os.environ.get(name)
    if value is None:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


ENVIRONMENT = os.environ.get("BRAINPINT_ENV", "development")
if ENVIRONMENT not in ENVIRONMENTS:
    raise ImproperlyConfigured(f"BRAINPINT_ENV must be one of {sorted(ENVIRONMENTS)}")
IS_PRODUCTION = ENVIRONMENT == "production"

DEBUG = env_bool("DJANGO_DEBUG", default=ENVIRONMENT == "development")

_secret_key = os.environ.get("DJANGO_SECRET_KEY", "")
if IS_PRODUCTION and len(_secret_key) < 50:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be at least 50 characters in production")
SECRET_KEY = _secret_key or "django-insecure-local-development-only"

# Locally the site is served as brainpint.local, mapped to this machine
# in /etc/hosts (see the README).
LOCAL_HOSTS = ["brainpint.local", "localhost", "127.0.0.1", "[::1]"]
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", default=[] if IS_PRODUCTION else LOCAL_HOSTS)
if IS_PRODUCTION and not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set in production")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "brainpint_platform.accounts",
    "brainpint_platform.questions",
    "brainpint_platform.quizzes",
    "brainpint_platform.games",
]

# Our own user model, which signs in by email. It must be set before
# the first migration: swapping it later is very hard.
AUTH_USER_MODEL = "accounts.User"

# Where sign-in lives, and where hosts land after signing in or out.
# These are URL names, so the paths can change without touching them.
LOGIN_URL = "accounts:sign_in"
LOGIN_REDIRECT_URL = "accounts:home"
LOGOUT_REDIRECT_URL = "accounts:sign_in"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves the CSS, JavaScript and images under STATIC_URL, since
    # gunicorn and Lambda serve only Python responses. It goes straight
    # after SecurityMiddleware so static files skip everything below.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page needs a signed-in user unless its view is marked
    # @login_not_required. It must come after AuthenticationMiddleware,
    # which sets request.user.
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "brainpint_platform.urls"
WSGI_APPLICATION = "brainpint_platform.wsgi.application"
ASGI_APPLICATION = "brainpint_platform.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# Locally this is the Docker Compose PostgreSQL; production must set
# DATABASE_URL.
_database_url = os.environ.get("DATABASE_URL", "")
if IS_PRODUCTION and not _database_url:
    raise ImproperlyConfigured("DATABASE_URL must be set in production")
DATABASES = {
    "default": dj_database_url.parse(
        _database_url or "postgresql://brainpint:brainpint@localhost:5434/brainpint",
        conn_max_age=60,
        conn_health_checks=True,
    ),
}
# Fail fast when the database is unreachable, so the health check
# answers quickly.
DATABASES["default"]["OPTIONS"] = {"connect_timeout": 3}

# Where games live while they are played, shared with the game API.
# Locally this is the Docker Compose Redis; production must set
# REDIS_URL.
REDIS_URL = os.environ.get("REDIS_URL", "")
if IS_PRODUCTION and not REDIS_URL:
    raise ImproperlyConfigured("REDIS_URL must be set in production")
REDIS_URL = REDIS_URL or "redis://localhost:6380/0"
# What every key starts with. Tests use another, to keep out of the way
# of real games.
REDIS_PREFIX = "brainpint"

# Where phones go to play: the game API's address, as the phones see it.
# The QR code on the big screen is made from it.
PLAYER_URL = os.environ.get("PLAYER_URL", "")
if IS_PRODUCTION and not PLAYER_URL:
    raise ImproperlyConfigured("PLAYER_URL must be set in production")
PLAYER_URL = (PLAYER_URL or "http://localhost:8001").rstrip("/")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/London"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# Static files that belong to no single app, such as vendored HTMX.
STATICFILES_DIRS = [BASE_DIR / "static"]
# `collectstatic` copies every app's static files here; the Docker image
# does this at build time (see the platform Dockerfile).
STATIC_ROOT = os.environ.get("DJANGO_STATIC_ROOT", str(BASE_DIR.parent.parent / "staticfiles"))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Production gets compressed files with a hash of their content in
    # the name (base.3f2a1c.css), so browsers can cache them for a year
    # and still fetch a new version the moment it changes. That needs
    # `collectstatic` first, so local runs and tests use plain names.
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if IS_PRODUCTION
            else "whitenoise.storage.CompressedStaticFilesStorage"
        ),
    },
}
# Outside production, serve files straight from each app's static
# folder and look for them on each request, so runserver and tests need
# no `collectstatic` and see edits at once. Production indexes the
# collected files once, at start-up.
WHITENOISE_USE_FINDERS = not IS_PRODUCTION
WHITENOISE_AUTOREFRESH = not IS_PRODUCTION

# Cookies only over HTTPS outside local development.
SESSION_COOKIE_SECURE = IS_PRODUCTION
CSRF_COOKIE_SECURE = IS_PRODUCTION

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}
