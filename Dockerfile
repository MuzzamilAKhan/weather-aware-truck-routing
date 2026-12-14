# Build the frontend using its checked-in npm lockfile.
FROM node:24-bookworm-slim AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --include=dev
COPY frontend/ ./
RUN npm run build

# Serve Django and the built React application from one origin.
FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.production
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements-production.txt ./
RUN python -m pip install --no-cache-dir -r requirements-production.txt
COPY backend/ ./
COPY --from=frontend-build /build/dist /app/frontend/dist
RUN python -m whitenoise.compress /app/frontend/dist \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app \
    && chown -R app:app /app
USER app
EXPOSE 10000
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py collectstatic --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile -"]
