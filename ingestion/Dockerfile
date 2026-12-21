FROM python:3.13-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    "sqlalchemy>=2.0,<2.1" \
    "psycopg2-binary>=2.9" \
    "neo4j>=6.4.1" \
    "httpx>=0.27" \
    "pyyaml>=6" \
    "pytest>=8"

COPY . .

# Default: the read-only graph projection report (every loader is run explicitly through make).
CMD ["python", "-m", "pipelines.v2_graph_loader", "--report"]
