FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_BIND=0.0.0.0

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 board \
    && useradd --uid 10001 --gid board --no-create-home board
COPY --chown=board:board noticeboard/ ./noticeboard/

USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "noticeboard.web"]
