FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY sql sql
EXPOSE 8000
CMD ["sh", "-c", "if [ -n \"${ECHO_RUNTIME_ENV_FILE:-}\" ]; then set -- --env-file \"$ECHO_RUNTIME_ENV_FILE\"; fi; exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" \"$@\""]

