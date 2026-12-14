
import pytest
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True

    with app.test_client() as test_client:
        yield test_client


def test_database_connection(client):
    response = client.get("/api/health")

    assert response.status_code == 200

    data = response.get_json()

    assert data["application"] == "FreshMart"
    assert data["database"] == "connected"
    assert data["status"] == "running"


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/products",
        "/api/suppliers",
        "/api/customers",
        "/api/sales",
        "/api/low-stock",
        "/api/stock-receipts"
    ]
)
def test_database_api_endpoints(client, endpoint):
    response = client.get(endpoint)

    assert response.status_code == 200
    assert response.get_json() is not None
