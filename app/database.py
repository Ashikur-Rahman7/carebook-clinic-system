import os
import sqlite3
from werkzeug.security import generate_password_hash

DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "clinic.db",
)

SPECIALTIES = [
    "General Medicine",
    "Cardiology",
    "Dermatology",
    "Orthopedics",
    "Pediatrics",
    "Neurology",
    "ENT",
    "Ophthalmology",
    "Psychiatry",
    "Dental",
]


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH, seed: bool = True) -> None:
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                phone TEXT DEFAULT '',
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'patient',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS doctors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE,
                name TEXT NOT NULL,
                specialty TEXT NOT NULL,
                room TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                doctor_id INTEGER NOT NULL,
                visit_date TEXT NOT NULL,
                visit_time TEXT NOT NULL,
                visit_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'BOOKED',
                reason TEXT DEFAULT '',
                doctor_notes TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (doctor_id) REFERENCES doctors(id)
            );

            CREATE TABLE IF NOT EXISTS bills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                appointment_id INTEGER NOT NULL,
                base_fee REAL NOT NULL,
                discount_type TEXT NOT NULL,
                final_amount REAL NOT NULL,
                payment_status TEXT NOT NULL DEFAULT 'PAID',
                FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE CASCADE
            );
            """
        )
        conn.commit()
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()
        }
        if "reason" not in existing_cols:
            conn.execute("ALTER TABLE appointments ADD COLUMN reason TEXT DEFAULT ''")
        if "doctor_notes" not in existing_cols:
            conn.execute("ALTER TABLE appointments ADD COLUMN doctor_notes TEXT DEFAULT ''")
        conn.commit()
        if seed:
            _seed_data(conn)
    finally:
        conn.close()


def _seed_data(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        # 10 Patients: patient0..patient9
        for i in range(10):
            uname = f"patient{i}"
            conn.execute(
                "INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'patient')",
                (
                    uname,
                    f"{uname}@gmail.com",
                    str(i) * 5,
                    generate_password_hash(uname),
                ),
            )

        # 10 Doctors: doctor0..doctor9
        for i in range(10):
            dname = f"doctor{i}"
            cur = conn.execute(
                "INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'doctor')",
                (
                    dname,
                    f"{dname}@gmail.com",
                    str(i) * 4,
                    generate_password_hash(dname),
                ),
            )
            conn.execute(
                "INSERT INTO doctors (user_id, name, specialty, room) VALUES (?, ?, ?, ?)",
                (cur.lastrowid, dname, SPECIALTIES[i % len(SPECIALTIES)], f"Room {100 + i}"),
            )

        # Admin account
        conn.execute(
            "INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'admin')",
            ("Clinic Admin", "admin@clinic.com", "01711-999999", generate_password_hash("admin123")),
        )

    conn.commit()
