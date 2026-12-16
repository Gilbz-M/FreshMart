import pytest
from app import app


@pytest.fixture
def client():
    app.config.update(TESTING=True, SECRET_KEY="freshmart-test-secret")
    with app.test_client() as test_client:
        yield test_client


def login_as(client, role="admin"):
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "test-user"
        session["role"] = role


def test_homepage_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"FreshMart" in response.data


def test_protected_api_requires_login(client):
    response = client.get("/api/products")
    assert response.status_code == 401


def test_missing_product_fields_are_rejected(client):
    login_as(client)
    response = client.post("/api/products", json={})
    assert response.status_code == 400


def test_missing_supplier_fields_are_rejected(client):
    login_as(client)
    response = client.post("/api/suppliers", json={})
    assert response.status_code == 400


def test_missing_customer_fields_are_rejected(client):
    login_as(client)
    response = client.post("/api/customers", json={})
    assert response.status_code == 400


def test_empty_sale_cart_is_rejected(client):
    login_as(client)
    response = client.post("/api/sales", json={"items": []})
    assert response.status_code == 400


def test_zero_restock_quantity_is_rejected(client):
    login_as(client)
    response = client.post("/api/restock", json={"product_id": 1, "supplier_id": 1, "quantity": 0})
    assert response.status_code == 400


def test_zero_loyalty_points_are_rejected(client):
    login_as(client)
    response = client.post("/api/customers/1/loyalty", json={"points": 0})
    assert response.status_code == 400


def test_cashier_cannot_add_products(client):
    login_as(client, "cashier")
    response = client.post("/api/products", json={})
    assert response.status_code == 403


def test_cashier_cannot_access_reports(client):
    login_as(client, "cashier")
    response = client.get("/api/reports/summary")
    assert response.status_code == 403
