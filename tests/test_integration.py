import pytest
from app import app, create_tables


@pytest.fixture(scope="session", autouse=True)
def prepare_database():
    create_tables()


@pytest.fixture
def admin_client():
    app.config.update(TESTING=True, SECRET_KEY="freshmart-integration-secret")
    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "integration-admin"
            session["role"] = "admin"
        yield client


@pytest.fixture
def cashier_client():
    app.config.update(TESTING=True, SECRET_KEY="freshmart-integration-secret")
    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = 999999
            session["username"] = "integration-cashier"
            session["role"] = "cashier"
        yield client


def test_database_health_is_connected(admin_client):
    response = admin_client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json()["database"] == "connected"


@pytest.mark.parametrize("endpoint", [
    "/api/products",
    "/api/suppliers",
    "/api/customers",
    "/api/sales",
    "/api/low-stock",
    "/api/stock-receipts",
])
def test_admin_can_read_existing_modules(admin_client, endpoint):
    response = admin_client.get(endpoint)
    assert response.status_code == 200
    assert response.is_json


def test_admin_can_generate_reports(admin_client):
    response = admin_client.get("/api/reports/summary")
    assert response.status_code == 200
    data = response.get_json()
    assert "totals" in data
    assert "best_sellers" in data
    assert "daily_sales" in data
    assert "inventory" in data


def test_cashier_can_read_pos_data(cashier_client):
    for endpoint in ["/api/products", "/api/suppliers", "/api/customers", "/api/sales", "/api/low-stock"]:
        response = cashier_client.get(endpoint)
        assert response.status_code == 200, endpoint


def test_cashier_is_blocked_from_admin_modules(cashier_client):
    assert cashier_client.get("/api/stock-receipts").status_code == 403
    assert cashier_client.get("/api/reports/summary").status_code == 403
    assert cashier_client.get("/api/users").status_code == 403
