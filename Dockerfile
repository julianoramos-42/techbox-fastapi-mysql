FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt
COPY app.py db.py ./
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
