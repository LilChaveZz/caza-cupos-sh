FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --create-home app

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

RUN mkdir -p /app/data && chown -R app:app /app/data

USER 1000:1000

HEALTHCHECK --interval=1m --timeout=10s --start-period=30s --retries=3 \
  CMD test -f /app/data/.alive && test $(($(date +%s)-$(stat -c %Y /app/data/.alive))) -lt 300

ENTRYPOINT ["python", "-m", "app.main"]
