import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from . import store
from .main import app


class DemoTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "DB", Path(temp) / "test.sqlite3"))
        self.client = self.enterContext(TestClient(app))
        self.assertIn("Find your", self.client.get("/").text)
        self.assertEqual(self.client.get("/images/events/chill-tuesday.svg").status_code, 200)
        self.credentials = dict(name="Test", email="test@example.invalid", password="testing-only")
        self.assertEqual(self.client.post("/api/auth/signup", json=self.credentials).status_code, 201)
        self.body = dict(entityType="TICKET_TYPE", entityId="chill-tuesday-ga", quantity=2)

    def hold(self):
        return self.client.post("/api/inventory/reserve", json=self.body).json()["data"]["id"]

    def test_booking(self):
        c = self.client
        self.assertEqual(len(c.get("/api/events?city=Gurgaon").json()["data"]), 1)
        self.assertEqual(c.get("/api/events/missing").status_code, 404)
        self.assertEqual(c.post("/api/inventory/reserve", json=self.body | {"quantity": -1}).status_code, 422)
        rid = self.hold()
        order = dict(reservationIds=[rid])
        self.assertEqual(c.post("/api/orders", json=dict(reservationIds=[rid, rid])).status_code, 409)
        result = c.post("/api/orders", json=order)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json()["data"]["totalAmountInPaise"], 106866)
        self.assertEqual(c.post("/api/orders", json=order).status_code, 409)
        self.assertEqual(len(c.get("/api/users/tickets").json()["data"]), 2)
        c.post("/api/auth/logout")
        self.assertEqual(c.get("/api/users/tickets").status_code, 401)
        self.assertEqual(c.post("/api/auth/login", json=self.credentials).status_code, 200)
        self.assertEqual(c.get("/api/users/statistics").json()["data"]["activeTickets"], 2)

    def test_ownership_and_expiry(self):
        c = self.client
        rid = self.hold()
        c.post("/api/auth/signup", json=self.credentials | {"email": "other@example.invalid"})
        order = dict(reservationIds=[rid])
        self.assertEqual(c.post("/api/orders", json=order).status_code, 409)
        c.post("/api/auth/login", json=self.credentials)
        db = store.connect()
        with db:
            db.execute("UPDATE holds SET expires=0")
        db.close()
        self.assertEqual(c.post("/api/orders", json=order).status_code, 409)
        self.body["quantity"] = 10
        holds = [self.hold() for _ in range(5)]
        self.assertEqual(c.post("/api/inventory/reserve", json=self.body).status_code, 409)
        c.post(f"/api/inventory/{holds[0]}/release")
        self.assertTrue(self.hold())
