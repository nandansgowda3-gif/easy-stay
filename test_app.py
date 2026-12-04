import os
import tempfile
import unittest
from datetime import date, timedelta

os.environ["DATABASE"] = os.path.join(tempfile.mkdtemp(), "test.db")
import app as easystay  # noqa: E402


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.c = easystay.app.test_client()

    def login(self):
        r = self.c.post("/api/login", json={"email": "demo@easystay.com", "password": "demo123"})
        self.assertEqual(r.status_code, 200)

    def book(self, **over):
        data = {"hotel_id": 9, "check_in": day(1), "check_out": day(3), "guests": 2, "rooms": 1,
                "payment": {"method": "card", "card_number": "4242 4242 4242 4242", "expiry": "12/40", "cvv": "123"}}
        data.update(over)
        return self.c.post("/api/bookings", json=data)

    def test_login_and_wrong_password(self):
        self.assertEqual(self.c.post("/api/login", json={"email": "demo@easystay.com", "password": "nope"}).status_code, 401)
        self.login()
        self.assertEqual(self.c.get("/api/me").get_json()["user"]["email"], "demo@easystay.com")

    def test_signup_duplicate(self):
        body = {"name": "Asha", "email": "asha@example.com", "password": "secret1"}
        self.assertEqual(self.c.post("/api/signup", json=body).status_code, 201)
        self.assertEqual(self.c.post("/api/signup", json=body).status_code, 409)

    def test_search(self):
        hs = self.c.get("/api/hotels?city=Delhi").get_json()["hotels"]
        self.assertEqual(len(hs), 3)
        hs = self.c.get("/api/hotels?name=harbor").get_json()["hotels"]
        self.assertEqual([h["name"] for h in hs], ["Harbor Light Hotel"])
        hs = self.c.get("/api/hotels?city=Delhi&max_price=3000").get_json()["hotels"]
        self.assertEqual(len(hs), 1)
        self.assertGreater(len(self.c.get("/api/cities").get_json()["cities"]), 10)

    def test_booking_requires_login(self):
        self.assertEqual(self.book().status_code, 401)

    def test_booking_price_and_bill(self):
        self.login()
        r = self.book(rooms=2, guests=4)
        self.assertEqual(r.status_code, 201)
        b = r.get_json()["booking"]
        self.assertEqual(b["subtotal"], 6200 * 2 * 2)
        self.assertEqual(b["tax"], round(6200 * 4 * 0.12))
        self.assertEqual(b["total"], b["subtotal"] + b["tax"])
        self.assertEqual(b["payment"], "Card ending 4242")
        self.assertTrue(b["paid"])
        self.assertIn(b["ref"], [x["ref"] for x in self.c.get("/api/bookings").get_json()["bookings"]])
        self.assertEqual(self.c.delete(f"/api/bookings/{b['ref']}").status_code, 200)
        self.assertNotIn(b["ref"], [x["ref"] for x in self.c.get("/api/bookings").get_json()["bookings"]])

    def test_validation(self):
        self.login()
        self.assertEqual(self.book(guests=7, rooms=2).status_code, 400)
        self.assertEqual(self.book(guests=1, rooms=2).status_code, 400)
        self.assertEqual(self.book(check_in=day(3), check_out=day(1)).status_code, 400)
        self.assertEqual(self.book(check_in=day(-2), check_out=day(1)).status_code, 400)
        bad = {"method": "card", "card_number": "123", "expiry": "12/40", "cvv": "123"}
        self.assertEqual(self.book(payment=bad).status_code, 400)
        old = {"method": "card", "card_number": "4242424242424242", "expiry": "01/20", "cvv": "123"}
        self.assertEqual(self.book(payment=old).status_code, 400)

    def test_pay_at_hotel_and_upi(self):
        self.login()
        b = self.book(payment={"method": "hotel"}).get_json()["booking"]
        self.assertFalse(b["paid"])
        b = self.book(payment={"method": "upi", "upi_id": "asha@okbank"}).get_json()["booking"]
        self.assertEqual(b["payment"], "UPI asha@okbank")

    def test_cannot_cancel_other_users_booking(self):
        self.login()
        ref = self.book().get_json()["booking"]["ref"]
        other = easystay.app.test_client()
        other.post("/api/signup", json={"name": "B", "email": "b@example.com", "password": "secret1"})
        self.assertEqual(other.delete(f"/api/bookings/{ref}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
