FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY worker.py .

# Drop to non-root
RUN useradd --create-home --shell /bin/bash worker
USER worker

ENTRYPOINT ["python", "worker.py"]
