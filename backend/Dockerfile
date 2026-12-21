FROM python:3.13-slim

WORKDIR /app

COPY pyproject.toml .
RUN pip install --no-cache-dir \
    "fastapi>=0.115" \
    "uvicorn[standard]>=0.34" \
    "sqlalchemy[asyncio]>=2.0,<2.2" \
    "asyncpg>=0.30" \
    "neo4j>=6.4.1" \
    "pydantic-settings>=2.7" \
    "httpx>=0.28" \
    "alembic>=1.14" \
    "openpyxl==3.1.5" \
    "psycopg2-binary>=2.9" \
    "pytest>=8.0" \
    "pytest-asyncio>=0.25" \
    "pandas>=2.2"

COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
