import os
import tempfile
import unittest
from unittest.mock import MagicMock

from app import create_app
from app.database import get_connection, init_db
from app.patterns import VisitFactory, get_discount_strategy
from app.services import BookingFacade, EmailService, PaymentGateway, SlotConflictError


class TestPatternsAndFacadeWithMocks(unittest.TestCase):
    def setUp(self) -> None:
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        init_db(self.db_path, seed=True)
        self.conn = get_connection(self.db_path)

        # Mock external dependencies
        self.mock_email = MagicMock(spec=EmailService)
        self.mock_gateway = MagicMock(spec=PaymentGateway)
        self.mock_gateway.charge.return_value = "PAID"
        self.facade = BookingFacade(self.mock_email, self.mock_gateway)

    def tearDown(self) -> None:
        self.conn.close()
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_visit_factory_creates_correct_fees(self) -> None:
        self.assertEqual(VisitFactory.create_visit("Standard").base_fee, 500.0)
        self.assertEqual(VisitFactory.create_visit("FollowUp").base_fee, 300.0)
        self.assertEqual(VisitFactory.create_visit("Emergency").base_fee, 1000.0)
        with self.assertRaises(ValueError):
            VisitFactory.create_visit("Unknown")

    def test_discount_strategy_calculations(self) -> None:
        self.assertEqual(get_discount_strategy("None").apply(500.0), 500.0)
        self.assertEqual(get_discount_strategy("Student").apply(500.0), 400.0)
        self.assertEqual(get_discount_strategy("Senior").apply(1000.0), 700.0)

    def test_facade_books_appointment_and_calls_mocks(self) -> None:
        booked = self.facade.book_appointment(
            conn=self.conn,
            user_id=1,
            doctor_id=1,
            visit_date="2026-12-10",
            visit_time="10:00",
            visit_type="Standard",
            discount_type="Student",
        )
        self.assertEqual(booked["final_amount"], 400.0)
        self.assertEqual(booked["status"], "BOOKED")
        self.mock_gateway.charge.assert_called_once_with(400.0)
        self.mock_email.send_confirmation.assert_called_once()

    def test_double_booking_same_doctor_slot_raises_conflict(self) -> None:
        self.facade.book_appointment(
            self.conn, 1, 1, "2026-12-10", "10:00", "Standard", "None"
        )
        with self.assertRaises(SlotConflictError):
            self.facade.book_appointment(
                self.conn, 2, 1, "2026-12-10", "10:00", "Emergency", "None"
            )


class TestWebRoutes(unittest.TestCase):
    def setUp(self) -> None:
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.app = create_app(db_path=self.db_path, seed=True)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_patient_and_doctor_registration_persists(self) -> None:
        res = self.client.post(
            "/register",
            data={
                "role": "patient",
                "name": "Sadia Rahman",
                "email": "sadia@example.com",
                "phone": "01811-223344",
                "password": "mypassword",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Sadia Rahman", res.data)

        self.client.get("/logout", follow_redirects=True)
        doc_res = self.client.post(
            "/register",
            data={
                "role": "doctor",
                "name": "Dr. Tariqul Islam",
                "email": "tariq@clinic.com",
                "phone": "01755-112233",
                "specialty": "Neurology",
                "room": "Room 401",
                "password": "docpassword",
            },
            follow_redirects=True,
        )
        self.assertEqual(doc_res.status_code, 200)
        self.assertIn(b"Doctor Portal", doc_res.data)
        self.assertIn(b"Neurology", doc_res.data)

        self.client.get("/logout", follow_redirects=True)
        login_res = self.client.post(
            "/login",
            data={"email": "sadia@example.com", "password": "mypassword"},
            follow_redirects=True,
        )
        self.assertIn(b"Welcome, Sadia Rahman!", login_res.data)

    def test_patient_book_doctor_complete_and_admin_workflow(self) -> None:
        # Patient enters on My Appointments (/), then books via /book
        home_res = self.client.post("/demo-login/patient", follow_redirects=True)
        self.assertIn(b"My Appointments", home_res.data)
        self.assertNotIn(b"Confirm &amp; Pay", home_res.data)

        book_res = self.client.post(
            "/book",
            data={
                "doctor_id": "1",
                "visit_date": "2026-12-15",
                "visit_time": "11:00",
                "visit_type": "FollowUp",
                "discount_type": "Senior",
                "reason": "Mild headache",
            },
            follow_redirects=True,
        )
        self.assertIn(b"210 BDT", book_res.data)
        self.assertIn(b"Mild headache", book_res.data)

        # Availability API reflects booked 11:00 slot as unavailable
        avail = self.client.get("/api/availability?doctor_id=1&date=2026-12-15").get_json()
        slot_11 = next(s for s in avail["slots"] if s["time"] == "11:00")
        self.assertFalse(slot_11["available"])

        prof_res = self.client.post(
            "/profile",
            data={"name": "patient0", "phone": "12345"},
            follow_redirects=True,
        )
        self.assertIn(b"Profile updated!", prof_res.data)

        # Doctor0 logs in with credentials and sees booked patient0, then completes with notes
        self.client.get("/logout", follow_redirects=True)
        doc_login = self.client.post(
            "/login",
            data={"email": "doctor0@gmail.com", "password": "doctor0"},
            follow_redirects=True,
        )
        self.assertEqual(doc_login.status_code, 200)
        self.assertIn(b"patient0", doc_login.data)

        comp = self.client.post(
            "/doctor",
            data={"action": "complete", "appt_id": "1", "doctor_notes": "Rest and hydration"},
            follow_redirects=True,
        )
        self.assertIn(b"COMPLETED", comp.data)
        self.assertIn(b"Rest and hydration", comp.data)

        # Receipt page renders cleanly with diagnosis note
        receipt = self.client.get("/appointments/1/receipt")
        self.assertEqual(receipt.status_code, 200)
        self.assertIn(b"Rest and hydration", receipt.data)

        # Admin logs in with sample email/password, adds a doctor, and exports CSV
        self.client.get("/logout", follow_redirects=True)
        admin_login = self.client.post(
            "/login",
            data={"email": "admin@clinic.com", "password": "admin123"},
            follow_redirects=True,
        )
        self.assertIn(b"Total Revenue", admin_login.data)

        csv_res = self.client.get("/admin/export.csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn(b"patient0", csv_res.data)

        add_doc = self.client.post(
            "/admin",
            data={
                "action": "add_doctor",
                "name": "Dr. Kamal",
                "email": "kamal@clinic.com",
                "password": "pass123",
                "specialty": "ENT",
                "room": "Room 105",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Dr. Kamal", add_doc.data)

    def test_availability_endpoint(self) -> None:
        res = self.client.get("/api/availability?doctor_id=1&date=2026-12-20")
        self.assertEqual(res.status_code, 200)
        self.assertGreater(len(res.get_json()["slots"]), 0)
        bad = self.client.get("/api/availability")
        self.assertEqual(bad.status_code, 400)


if __name__ == "__main__":
    unittest.main()
