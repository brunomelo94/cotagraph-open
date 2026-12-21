from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://cotagraph:localdev_only@postgres:5432/cotagraph"
    database_url_sync: str = "postgresql://cotagraph:localdev_only@postgres:5432/cotagraph"
    neo4j_uri: str = "bolt://neo4j:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "localdev_only"
    # How long startup keeps retrying a database that is not accepting connections yet (reboot race);
    # 0 or less waits without a deadline.
    startup_wait_seconds: float = 0.0
    secret_key: str = "dev_secret_key_change_in_production"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
