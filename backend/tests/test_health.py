import pytest

@pytest.mark.asyncio
async def test_health_no_redis(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "pg" in data
    assert "neo4j" in data
    assert "redis" not in data
