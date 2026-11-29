import csv
from functools import wraps
import io
import os
from flask import (
    Flask,
    Response,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from app.database import DEFAULT_DB_PATH, get_connection, init_db
from app.services import (
    BookingFacade,
    EmailService,
    PaymentGateway,
    STANDARD_SLOTS,
    SlotConflictError,
)


def create_app(
    db_path: str = DEFAULT_DB_PATH,
    seed: bool = True,
    email_service: EmailService | None = None,
    payment_gateway: PaymentGateway | None = None,
) -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "simple-clinic-dev-secret")
    app.config["DB_PATH"] = db_path

    mailer = email_service or EmailService()
    gateway = payment_gateway or PaymentGateway()
    facade = BookingFacade(mailer, gateway)

    init_db(db_path, seed=seed)

    def get_db():
        if "db" not in g:
            g.db = get_connection(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(exception=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.before_request
    def load_user():
        uid = session.get("user_id")
        g.user = None
        if uid is not None:
            g.user = get_db().execute(
                "SELECT id, name, email, phone, role FROM users WHERE id = ?", (uid,)
            ).fetchone()

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped

    def _home_for_role(role: str):
        if role == "admin":
            return redirect(url_for("admin_panel"))
        if role == "doctor":
            return redirect(url_for("doctor_panel"))
        return redirect(url_for("dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = get_db().execute(
                "SELECT * FROM users WHERE LOWER(email) = ?", (email,)
            ).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session["user_id"] = user["id"]
                flash(f"Welcome, {user['name']}!", "success")
                return _home_for_role(user["role"])
            flash("Invalid email or password.", "danger")
        return render_template("login.html")

    @app.route("/demo-login/<role>", methods=["POST"])
    def demo_login(role: str):
        if role not in ("patient", "doctor"):
            flash("Invalid role.", "danger")
            return redirect(url_for("login"))
        user = get_db().execute(
            "SELECT * FROM users WHERE role = ? ORDER BY id ASC LIMIT 1", (role,)
        ).fetchone()
        if user is None:
            flash("Demo account not found.", "danger")
            return redirect(url_for("login"))
        session["user_id"] = user["id"]
        flash(f"Signed in as {user['name']} ({user['role']}).", "success")
        return _home_for_role(user["role"])

    @app.route("/register", methods=["POST"])
    def register():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "patient").strip().lower()
        if role not in ("patient", "doctor"):
            role = "patient"

        if not name or not email or len(password) < 4:
            flash("Name, email, and password (min 4 chars) are required.", "danger")
            return redirect(url_for("login"))

        db = get_db()
        if db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
            flash("Email is already registered.", "danger")
            return redirect(url_for("login"))

        cur = db.execute(
            "INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, ?)",
            (name, email, phone, generate_password_hash(password), role),
        )
        new_user_id = cur.lastrowid

        if role == "doctor":
            specialty = request.form.get("specialty", "").strip() or "General Medicine"
            room = request.form.get("room", "").strip() or "Room 102"
            db.execute(
                "INSERT INTO doctors (user_id, name, specialty, room) VALUES (?, ?, ?, ?)",
                (new_user_id, name, specialty, room),
            )

        db.commit()
        session["user_id"] = new_user_id
        flash(f"Registered as {role} and saved!", "success")
        return _home_for_role(role)

    @app.route("/logout")
    def logout():
        session.clear()
        flash("Logged out.", "info")
        return redirect(url_for("login"))

    @app.route("/", methods=["GET"])
    @login_required
    def dashboard():
        if g.user["role"] == "doctor":
            return redirect(url_for("doctor_panel"))
        if g.user["role"] == "admin":
            return redirect(url_for("admin_panel"))

        db = get_db()
        all_appts = db.execute(
            """
            SELECT a.*, d.name AS doctor_name, d.specialty, d.room,
                   b.id AS bill_id, b.base_fee, b.discount_type, b.final_amount, b.payment_status
            FROM appointments a
            JOIN doctors d ON a.doctor_id = d.id
            JOIN bills b ON b.appointment_id = a.id
            WHERE a.user_id = ?
            ORDER BY a.id DESC
            """,
            (g.user["id"],),
        ).fetchall()

        status_filter = request.args.get("status", "ALL").upper()
        if status_filter in ("BOOKED", "COMPLETED", "CANCELLED"):
            filtered = [a for a in all_appts if a["status"] == status_filter]
        else:
            status_filter = "ALL"
            filtered = all_appts

        stats = {
            "total": len(all_appts),
            "booked": sum(1 for a in all_appts if a["status"] == "BOOKED"),
            "completed": sum(1 for a in all_appts if a["status"] == "COMPLETED"),
            "total_spent": sum(a["final_amount"] for a in all_appts if a["status"] != "CANCELLED"),
        }

        return render_template(
            "dashboard.html",
            user=g.user,
            appointments=filtered,
            all_appointments=all_appts,
            stats=stats,
            status_filter=status_filter,
        )

    @app.route("/book", methods=["GET", "POST"])
    @login_required
    def book_page():
        if g.user["role"] != "patient":
            return _home_for_role(g.user["role"])

        db = get_db()
        if request.method == "POST":
            try:
                booked = facade.book_appointment(
                    conn=db,
                    user_id=g.user["id"],
                    doctor_id=int(request.form.get("doctor_id", 0)),
                    visit_date=request.form.get("visit_date", ""),
                    visit_time=request.form.get("visit_time", ""),
                    visit_type=request.form.get("visit_type", "Standard"),
                    discount_type=request.form.get("discount_type", "None"),
                    reason=request.form.get("reason", ""),
                )
                flash(
                    f"Booked {booked['doctor_name']}! Bill: {booked['final_amount']} BDT ({booked['payment_status']}).",
                    "success",
                )
                return redirect(url_for("dashboard"))
            except (SlotConflictError, ValueError) as exc:
                flash(str(exc), "danger")
                return redirect(url_for("book_page"))

        doctors = db.execute("SELECT * FROM doctors ORDER BY name ASC").fetchall()
        specialties = sorted({d["specialty"] for d in doctors})
        return render_template(
            "book.html",
            user=g.user,
            doctors=doctors,
            specialties=specialties,
            slots=STANDARD_SLOTS,
        )

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile_page():
        if g.user["role"] != "patient":
            return _home_for_role(g.user["role"])

        db = get_db()
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            phone = request.form.get("phone", "").strip()
            if name:
                db.execute(
                    "UPDATE users SET name = ?, phone = ? WHERE id = ?",
                    (name, phone, g.user["id"]),
                )
                db.commit()
                flash("Profile updated!", "success")
            return redirect(url_for("profile_page"))

        return render_template("profile.html", user=g.user)

    @app.route("/appointments/<int:appt_id>/receipt", methods=["GET"])
    @login_required
    def appointment_receipt(appt_id: int):
        db = get_db()
        appt = db.execute(
            """
            SELECT a.*, u.name AS patient_name, u.phone AS patient_phone, u.email AS patient_email,
                   d.name AS doctor_name, d.specialty, d.room, d.user_id AS doctor_user_id,
                   b.id AS bill_id, b.base_fee, b.discount_type, b.final_amount, b.payment_status
            FROM appointments a
            JOIN users u ON a.user_id = u.id
            JOIN doctors d ON a.doctor_id = d.id
            JOIN bills b ON b.appointment_id = a.id
            WHERE a.id = ?
            """,
            (appt_id,),
        ).fetchone()
        if appt is None:
            flash("Appointment not found.", "danger")
            return _home_for_role(g.user["role"])

        allowed = (
            appt["user_id"] == g.user["id"]
            or appt["doctor_user_id"] == g.user["id"]
            or g.user["role"] == "admin"
        )
        if not allowed:
            flash("Unauthorized access.", "danger")
            return _home_for_role(g.user["role"])

        return render_template("receipt.html", appt=appt)

    @app.route("/doctor", methods=["GET", "POST"])
    @login_required
    def doctor_panel():
        if g.user["role"] != "doctor":
            flash("Doctor access required.", "danger")
            return _home_for_role(g.user["role"])

        db = get_db()
        doctor = db.execute(
            "SELECT * FROM doctors WHERE user_id = ?", (g.user["id"],)
        ).fetchone()

        if request.method == "POST" and doctor:
            action = request.form.get("action")
            if action == "update_doctor":
                name = request.form.get("name", "").strip()
                phone = request.form.get("phone", "").strip()
                specialty = request.form.get("specialty", "").strip()
                room = request.form.get("room", "").strip()
                if name and specialty and room:
                    db.execute(
                        "UPDATE users SET name = ?, phone = ? WHERE id = ?",
                        (name, phone, g.user["id"]),
                    )
                    db.execute(
                        "UPDATE doctors SET name = ?, specialty = ?, room = ? WHERE id = ?",
                        (name, specialty, room, doctor["id"]),
                    )
                    db.commit()
                    flash("Doctor profile updated!", "success")
            elif action == "complete":
                appt_id = int(request.form.get("appt_id", 0))
                notes = request.form.get("doctor_notes", "").strip()
                db.execute(
                    "UPDATE appointments SET status = 'COMPLETED', doctor_notes = ? WHERE id = ? AND doctor_id = ?",
                    (notes, appt_id, doctor["id"]),
                )
                db.commit()
                flash("Appointment marked COMPLETED.", "success")
            return redirect(url_for("doctor_panel"))

        my_patients = []
        if doctor:
            my_patients = db.execute(
                """
                SELECT a.*, u.name AS patient_name, u.phone AS patient_phone,
                       b.final_amount, b.discount_type
                FROM appointments a
                JOIN users u ON a.user_id = u.id
                JOIN bills b ON b.appointment_id = a.id
                WHERE a.doctor_id = ?
                ORDER BY a.visit_date ASC, a.visit_time ASC
                """,
                (doctor["id"],),
            ).fetchall()

        doc_stats = {
            "total": len(my_patients),
            "booked": sum(1 for a in my_patients if a["status"] == "BOOKED"),
            "completed": sum(1 for a in my_patients if a["status"] == "COMPLETED"),
            "revenue": sum(a["final_amount"] for a in my_patients if a["status"] != "CANCELLED"),
        }
        return render_template(
            "doctor.html",
            user=g.user,
            doctor=doctor,
            appointments=my_patients,
            stats=doc_stats,
        )

    @app.route("/appointments/<int:appt_id>/cancel", methods=["POST"])
    @login_required
    def cancel_appointment(appt_id: int):
        db = get_db()
        appt = db.execute("SELECT * FROM appointments WHERE id = ?", (appt_id,)).fetchone()
        doctor = db.execute(
            "SELECT id FROM doctors WHERE user_id = ?", (g.user["id"],)
        ).fetchone()
        is_assigned_doctor = doctor is not None and appt and appt["doctor_id"] == doctor["id"]

        if appt and (appt["user_id"] == g.user["id"] or is_assigned_doctor or g.user["role"] == "admin"):
            db.execute("UPDATE appointments SET status = 'CANCELLED' WHERE id = ?", (appt_id,))
            db.commit()
            flash("Appointment cancelled.", "info")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/admin", methods=["GET", "POST"])
    @login_required
    def admin_panel():
        if g.user["role"] != "admin":
            flash("Admin access required.", "danger")
            return _home_for_role(g.user["role"])

        db = get_db()
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add_doctor":
                name = request.form.get("name", "").strip()
                email = request.form.get("email", "").strip().lower()
                password = request.form.get("password", "") or "pass123"
                specialty = request.form.get("specialty", "").strip()
                room = request.form.get("room", "").strip()
                if not name or not email or not specialty or not room:
                    flash("All doctor fields including email are required.", "danger")
                elif db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
                    flash("A user with that email already exists.", "danger")
                else:
                    cur = db.execute(
                        "INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, '', ?, 'doctor')",
                        (name, email, generate_password_hash(password)),
                    )
                    db.execute(
                        "INSERT INTO doctors (user_id, name, specialty, room) VALUES (?, ?, ?, ?)",
                        (cur.lastrowid, name, specialty, room),
                    )
                    db.commit()
                    flash(f"Added {name} (login: {email}).", "success")
            elif action == "complete":
                appt_id = int(request.form.get("appt_id", 0))
                db.execute("UPDATE appointments SET status = 'COMPLETED' WHERE id = ?", (appt_id,))
                db.commit()
                flash("Appointment marked COMPLETED.", "success")
            return redirect(url_for("admin_panel"))

        all_appts = db.execute(
            """
            SELECT a.*, u.name AS patient_name, u.phone, d.name AS doctor_name, d.specialty,
                   b.final_amount, b.discount_type
            FROM appointments a
            JOIN users u ON a.user_id = u.id
            JOIN doctors d ON a.doctor_id = d.id
            JOIN bills b ON b.appointment_id = a.id
            ORDER BY a.id DESC
            """
        ).fetchall()
        doctors = db.execute(
            """
            SELECT d.*, u.email AS doctor_email
            FROM doctors d
            LEFT JOIN users u ON d.user_id = u.id
            ORDER BY d.id ASC
            """
        ).fetchall()
        users = db.execute("SELECT id, name, email, phone, role FROM users ORDER BY id ASC").fetchall()
        total_revenue = sum(r["final_amount"] for r in all_appts if r["status"] != "CANCELLED")
        patient_count = sum(1 for u in users if u["role"] == "patient")
        return render_template(
            "admin.html",
            user=g.user,
            appointments=all_appts,
            doctors=doctors,
            users=users,
            patient_count=patient_count,
            total_revenue=total_revenue,
        )

    @app.route("/admin/export.csv", methods=["GET"])
    @login_required
    def admin_export_csv():
        if g.user["role"] != "admin":
            flash("Admin access required.", "danger")
            return _home_for_role(g.user["role"])

        rows = get_db().execute(
            """
            SELECT a.id, u.name AS patient, d.name AS doctor, d.specialty,
                   a.visit_date, a.visit_time, a.visit_type, a.status,
                   b.base_fee, b.discount_type, b.final_amount
            FROM appointments a
            JOIN users u ON a.user_id = u.id
            JOIN doctors d ON a.doctor_id = d.id
            JOIN bills b ON b.appointment_id = a.id
            ORDER BY a.id ASC
            """
        ).fetchall()

        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["ID", "Patient", "Doctor", "Specialty", "Date", "Time", "Type", "Status", "Base Fee", "Discount", "Final Amount"])
        for r in rows:
            writer.writerow([r["id"], r["patient"], r["doctor"], r["specialty"], r["visit_date"], r["visit_time"], r["visit_type"], r["status"], r["base_fee"], r["discount_type"], r["final_amount"]])

        return Response(
            out.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=clinic_appointments.csv"},
        )

    # --- Lightweight OpenAPI 3.0 Spec & JSON Endpoints (New Tool) ---
    @app.route("/api/doctors", methods=["GET"])
    def api_doctors():
        rows = get_db().execute("SELECT id, name, specialty, room FROM doctors ORDER BY id ASC").fetchall()
        return jsonify({"doctors": [dict(r) for r in rows]})

    @app.route("/api/availability", methods=["GET"])
    def api_availability():
        doctor_id = request.args.get("doctor_id", type=int)
        visit_date = request.args.get("date", "")
        if not doctor_id or not visit_date:
            return jsonify({"error": "doctor_id and date query params are required"}), 400
        slots = facade.get_slot_status(get_db(), doctor_id, visit_date)
        return jsonify({"doctor_id": doctor_id, "date": visit_date, "slots": slots})

    @app.route("/api/summary", methods=["GET"])
    def api_summary():
        db = get_db()
        total_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_appts = db.execute("SELECT COUNT(*) FROM appointments WHERE status != 'CANCELLED'").fetchone()[0]
        revenue = db.execute(
            """
            SELECT COALESCE(SUM(b.final_amount), 0)
            FROM bills b JOIN appointments a ON b.appointment_id = a.id
            WHERE a.status != 'CANCELLED'
            """
        ).fetchone()[0]
        return jsonify({"users": total_users, "active_appointments": total_appts, "total_revenue_bdt": revenue})

    @app.route("/openapi.json", methods=["GET"])
    def openapi_spec():
        return jsonify(
            {
                "openapi": "3.0.3",
                "info": {"title": "CareBook Simple Clinic API", "version": "1.1.0"},
                "paths": {
                    "/api/doctors": {"get": {"summary": "List available doctors", "responses": {"200": {"description": "OK"}}}},
                    "/api/availability": {"get": {"summary": "Check time-slot availability for a doctor and date", "responses": {"200": {"description": "OK"}}}},
                    "/api/summary": {"get": {"summary": "Get clinic user, booking, and revenue summary", "responses": {"200": {"description": "OK"}}}},
                },
            }
        )

    return app
