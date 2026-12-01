FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /opt/range

FROM base AS fixture
COPY attack_path/__init__.py attack_path/lab.py attack_path/fixture.py ./attack_path/
USER 10001:10001
CMD ["python", "-m", "attack_path.fixture"]

FROM base AS api
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY attack_path/ ./attack_path/
USER 10001:10001
CMD ["uvicorn", "attack_path.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
