# One image, two processes. Default command = web app. The worker runs the same
# image with the command `python -m overload.worker sync` or `... drain`.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8000

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install . && useradd --uid 10001 --no-create-home app

# Run as a non-root user. App Service sends traffic to $PORT (WEBSITES_PORT in Terraform).
USER app
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn overload.web:create_app --factory --host 0.0.0.0 --port ${PORT} --workers 2"]
