"""Production-only settings for the single-origin hosted assessment demo."""

import os
import re

# The existing base settings validate hosts and secrets during import.
# Set the host before importing them. Never use a wildcard host.
os.environ["DJANGO_DEBUG"] = "False"
render_hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if render_hostname:
    os.environ.setdefault("DJANGO_ALLOWED_HOSTS", render_hostname)
    os.environ.setdefault("CSRF_TRUSTED_ORIGINS", f"https://{render_hostname}")

from .settings import *  # noqa: E402,F403

DEBUG = False
if render_hostname and render_hostname not in ALLOWED_HOSTS:
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, render_hostname]

# Render terminates HTTPS at its trusted reverse proxy. The public demo
# uses same-origin API requests; no cross-origin browser access is needed.
CORS_ALLOWED_ORIGINS = []
CORS_ALLOW_ALL_ORIGINS = False
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]
SECURE_HSTS_SECONDS = 3600
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# WhiteNoise serves the Vite build at / without rewriting API URLs.
# The existing Django staticfiles configuration remains available.
MIDDLEWARE = list(MIDDLEWARE)
security_index = MIDDLEWARE.index("django.middleware.security.SecurityMiddleware")
MIDDLEWARE.insert(security_index + 1, "whitenoise.middleware.WhiteNoiseMiddleware")
if "django.middleware.gzip.GZipMiddleware" not in MIDDLEWARE:
    MIDDLEWARE.insert(security_index + 2, "django.middleware.gzip.GZipMiddleware")

WHITENOISE_ROOT = BASE_DIR.parent / "frontend" / "dist"
WHITENOISE_INDEX_FILE = True
WHITENOISE_ALLOW_ALL_ORIGINS = False
WHITENOISE_AUTOREFRESH = False
WHITENOISE_MAX_AGE = 60


def vite_immutable_file_test(path, url):
    """Cache only fingerprinted Vite assets as immutable."""
    return bool(re.fullmatch(r"/assets/[^/]+-[A-Za-z0-9_-]{8,}\.[^/]+", url))


WHITENOISE_IMMUTABLE_FILE_TEST = vite_immutable_file_test

# Keep the prototype's process-local cache bounded on a small instance.
CACHES["default"].setdefault("OPTIONS", {})["MAX_ENTRIES"] = 512
DATA_UPLOAD_MAX_MEMORY_SIZE = 64 * 1024

# Allow legitimate cross-origin map tile requests
# without exposing URL paths or query parameters.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
