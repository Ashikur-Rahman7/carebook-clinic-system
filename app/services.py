import sqlite3
from typing import List

from app.patterns import VisitFactory, get_discount_strategy

STANDARD_SLOTS = ["09:00", "10:00", "11:00", "12:00", "15:00", "16:00", "17:00"]


class SlotConflictError(ValueError):
    """Raised when a doctor already has an active appointment in that slot."""


class EmailService:
    """Mockable external email notification service."""

    def __init__(self) -> None:
        self.sent: List[dict] = []

    def send_confirmation(self, to_email: str, subject: str, body: str) -> bool:
        if not to_email:
            return False
        self.sent.append({"to": to_email, "subject": subject, "body": body})
        return True


class PaymentGateway:
    """Mockable external payment service."""

    def charge(self, amount: float) -> str:
        if amount < 0:
            raise ValueError("Amount cannot be negative.")
        return "PAID"


# --- 3. STRUCTURAL PATTERN: Facade ---
class BookingFacade:
    """Coordinates slot check, visit factory, discount strategy, payment, DB save, and email."""

    def __init__(
        self,
        email_service: EmailService,
        payment_gateway: PaymentGateway,
    ) -> None:
        self.email_service = email_service
        self.payment_gateway = payment_gateway

    def is_slot_available(
        self, conn: sqlite3.Connection, doctor_id: int, visit_date: str, visit_time: str
    ) -> bool:
        conflict = conn.execute(
            """
            SELECT id FROM appointments
            WHERE doctor_id = ? AND visit_date = ? AND visit_time = ? AND status != 'CANCELLED'
            """,
            (doctor_id, visit_date, visit_time),
        ).fetchone()
        return conflict is None

    def get_slot_status(
        self, conn: sqlite3.Connection, doctor_id: int, visit_date: str
    ) -> List[dict]:
        rows = conn.execute(
            """
            SELECT visit_time FROM appointments
            WHERE doctor_id = ? AND visit_date = ? AND status != 'CANCELLED'
            """,
            (doctor_id, visit_date),
        ).fetchall()
        booked_times = {r["visit_time"] for r in rows}
        return [
            {"time": slot, "available": slot not in booked_times}
            for slot in STANDARD_SLOTS
        ]

    def book_appointment(
        self,
        conn: sqlite3.Connection,
        user_id: int,
        doctor_id: int,
        visit_date: str,
        visit_time: str,
        visit_type: str,
        discount_type: str = "None",
        reason: str = "",
    ) -> dict:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
        if user is None or doctor is None:
            raise ValueError("Valid user and doctor are required.")
        if not visit_date or not visit_time:
            raise ValueError("Visit date and time are required.")

        if not self.is_slot_available(conn, doctor_id, visit_date, visit_time):
            raise SlotConflictError(
                f"{doctor['name']} is already booked on {visit_date} at {visit_time}."
            )

        visit = VisitFactory.create_visit(visit_type)
        strategy = get_discount_strategy(discount_type)
        final_amount = strategy.apply(visit.base_fee)
        payment_status = self.payment_gateway.charge(final_amount)

        cur = conn.execute(
            """
            INSERT INTO appointments (user_id, doctor_id, visit_date, visit_time, visit_type, status, reason)
            VALUES (?, ?, ?, ?, ?, 'BOOKED', ?)
            """,
            (user_id, doctor_id, visit_date, visit_time, visit.visit_type, (reason or "").strip()),
        )
        appointment_id = cur.lastrowid

        conn.execute(
            """
            INSERT INTO bills (appointment_id, base_fee, discount_type, final_amount, payment_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (appointment_id, visit.base_fee, strategy.name, final_amount, payment_status),
        )
        conn.commit()

        self.email_service.send_confirmation(
            to_email=user["email"],
            subject=f"Appointment Confirmed: {doctor['name']}",
            body=(
                f"Hi {user['name']}, your {visit.visit_type} visit on {visit_date} at {visit_time} "
                f"is booked. Total paid: {final_amount} BDT ({strategy.name} discount)."
            ),
        )

        row = conn.execute(
            """
            SELECT a.*, b.base_fee, b.discount_type, b.final_amount, b.payment_status,
                   d.name AS doctor_name
            FROM appointments a
            JOIN bills b ON b.appointment_id = a.id
            JOIN doctors d ON d.id = a.doctor_id
            WHERE a.id = ?
            """,
            (appointment_id,),
        ).fetchone()
        return dict(row)
