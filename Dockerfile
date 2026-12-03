FROM python:3.11.9-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY diagnostics ./diagnostics
RUN mkdir -p /var/lib/opspilot && chown 65532:65532 /var/lib/opspilot
USER 65532:65532
