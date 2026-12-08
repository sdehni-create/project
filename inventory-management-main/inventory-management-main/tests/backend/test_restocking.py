"""
Tests for restocking API endpoints.
"""
import pytest


class TestRestockRecommendations:
    """Test suite for the budget-based restock recommendations."""

    def test_zero_budget_recommends_nothing(self, client):
        """A zero budget cannot afford any item."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_cost"] == 0
        assert data["max_budget"] > 0

    def test_negative_budget_rejected(self, client):
        """A negative budget is a bad request."""
        response = client.get("/api/restocking/recommendations?budget=-5")
        assert response.status_code == 400

    def test_total_never_exceeds_budget(self, client):
        """Recommended spend must fit within the budget at every level."""
        for budget in (100, 1000, 5000, 20000):
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget
            assert data["remaining_budget"] == pytest.approx(budget - data["total_cost"])

    def test_larger_budget_recommends_more(self, client):
        """More budget never buys fewer units."""
        small = client.get("/api/restocking/recommendations?budget=1000").json()
        large = client.get("/api/restocking/recommendations?budget=20000").json()
        assert sum(i["quantity"] for i in large["items"]) >= sum(i["quantity"] for i in small["items"])

    def test_max_budget_covers_every_shortfall(self, client):
        """At max_budget every item is fully funded."""
        max_budget = client.get("/api/restocking/recommendations?budget=0").json()["max_budget"]
        data = client.get(f"/api/restocking/recommendations?budget={max_budget}").json()
        assert len(data["items"]) > 0
        assert all(not item["partial"] for item in data["items"])

    def test_items_ordered_by_shortfall(self, client):
        """The largest shortfall is funded first."""
        max_budget = client.get("/api/restocking/recommendations?budget=0").json()["max_budget"]
        items = client.get(f"/api/restocking/recommendations?budget={max_budget}").json()["items"]
        shortfalls = [i["shortfall"] for i in items]
        assert shortfalls == sorted(shortfalls, reverse=True)

    def test_item_structure(self, client):
        """Each recommended item carries cost and lead time."""
        data = client.get("/api/restocking/recommendations?budget=20000").json()
        item = data["items"][0]
        for field in ("item_sku", "item_name", "quantity", "unit_cost", "line_total", "lead_time_days"):
            assert field in item
        assert item["line_total"] == pytest.approx(item["quantity"] * item["unit_cost"])


class TestRestockOrders:
    """Test suite for submitting and listing restock orders."""

    def _first_recommendation(self, client):
        data = client.get("/api/restocking/recommendations?budget=20000").json()
        return data["items"][0]

    def test_place_order(self, client):
        """A valid order is accepted and gets a lead time."""
        item = self._first_recommendation(client)
        response = client.post("/api/restocking/orders", json={
            "items": [{"item_sku": item["item_sku"], "quantity": item["quantity"]}],
            "budget": 20000,
        })
        assert response.status_code == 200

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["lead_time_days"] == item["lead_time_days"]
        assert order["total_cost"] == pytest.approx(item["line_total"])
        assert order["expected_delivery"] > order["submitted_date"]

    def test_lead_time_is_longest_item(self, client):
        """Order lead time is the slowest item's lead time."""
        data = client.get("/api/restocking/recommendations?budget=100000").json()
        items = data["items"]
        assert len(items) > 1
        response = client.post("/api/restocking/orders", json={
            "items": [{"item_sku": i["item_sku"], "quantity": 1} for i in items],
        })
        assert response.json()["lead_time_days"] == max(i["lead_time_days"] for i in items)

    def test_empty_order_rejected(self, client):
        """An order without items is a bad request."""
        response = client.post("/api/restocking/orders", json={"items": []})
        assert response.status_code == 400

    def test_unknown_sku_rejected(self, client):
        """Unknown SKUs return 404."""
        response = client.post("/api/restocking/orders", json={
            "items": [{"item_sku": "NOPE-000", "quantity": 1}],
        })
        assert response.status_code == 404

    def test_invalid_quantity_rejected(self, client):
        """Zero or negative quantities are a bad request."""
        item = self._first_recommendation(client)
        response = client.post("/api/restocking/orders", json={
            "items": [{"item_sku": item["item_sku"], "quantity": 0}],
        })
        assert response.status_code == 400

    def test_over_budget_rejected(self, client):
        """An order costing more than the stated budget is rejected."""
        item = self._first_recommendation(client)
        response = client.post("/api/restocking/orders", json={
            "items": [{"item_sku": item["item_sku"], "quantity": item["quantity"]}],
            "budget": 1,
        })
        assert response.status_code == 400

    def test_submitted_orders_listed_newest_first(self, client):
        """Submitted orders appear in the list, newest first."""
        assert client.get("/api/restocking/orders").json() == []

        item = self._first_recommendation(client)
        line = {"items": [{"item_sku": item["item_sku"], "quantity": 1}]}
        first = client.post("/api/restocking/orders", json=line).json()
        second = client.post("/api/restocking/orders", json=line).json()

        listed = client.get("/api/restocking/orders").json()
        assert [o["id"] for o in listed] == [second["id"], first["id"]]


class TestRestockDefaults:
    """Test suite for the unconstrained recommendation call."""

    def test_missing_budget_defaults_to_max(self, client):
        """Without a budget every shortfall is fully funded."""
        data = client.get("/api/restocking/recommendations").json()
        assert data["budget"] == data["max_budget"]
        assert len(data["items"]) > 0
        assert all(not item["partial"] for item in data["items"])
