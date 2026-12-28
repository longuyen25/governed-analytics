from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.assistant import Assistant
from app.catalog import Catalog
from app.identity import Directory
from app.main import app
from app.planners.offline import OfflinePlanner
from app.query import QueryLayer, open_warehouse

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def connection():
    path = ROOT / "data" / "warehouse.duckdb"
    assert path.exists(), "Run ./start.sh --build-only first"
    return open_warehouse(path)


@pytest.fixture(scope="session")
def layer(connection):
    return QueryLayer(connection, Catalog())


@pytest.fixture(scope="session")
def users(connection):
    return Directory(connection).users


@pytest.fixture(scope="session")
def assistant(layer):
    return Assistant(layer, OfflinePlanner())


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def signed_in(client):
    def sign_in(user_id):
        assert client.post("/api/session", json={"user_id": user_id}).status_code == 200
        return client
    return sign_in
