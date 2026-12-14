
import pytest
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True

    with app.test_client() as test_client:
        yield test_client


def test_homepage_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"FreshMart" in response.data


def test_product_requires_fields(client):
    response = client.post("/api/products", json={})
    assert response.status_code == 400


def test_supplier_requires_fields(client):
    response = client.post("/api/suppliers", json={})
    assert response.status_code == 400


def test_customer_requires_fields(client):
    response = client.post("/api/customers", json={})
    assert response.status_code == 400


def test_sale_requires_cart_items(client):
    response = client.post("/api/sales", json={"items": []})
    assert response.status_code == 400


def test_restock_rejects_zero_quantity(client):
    response = client.post(
        "/api/restock",
        json={
            "product_id": 1,
            "supplier_id": 1,
            "quantity": 0
        }
    )
    assert response.status_code == 400


def test_loyalty_rejects_zero_points(client):
    response = client.post(
        "/api/customers/1/loyalty",
        json={"points": 0}
    )
    assert response.status_code == 400
