FROM python:3.12-slim

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml ./
RUN uv pip install --system \
    "fastapi>=0.110.0" \
    "uvicorn>=0.28.0" \
    "google-adk[gcp]>=2.0.0,<3.0.0" \
    "google-cloud-aiplatform>=1.156.0" \
    "google-cloud-firestore>=2.28.0" \
    "jinja2>=3.1.2"

COPY config.py main.py models.py store.py agent_client.py ics_export.py plan_view.py ./
COPY templates ./templates

EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
