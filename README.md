# CareBook — Simple Clinic Appointment & Billing App

A clean, beginner-friendly Flask + SQLite web application built for **CSE 3206 – Software Engineering Sessional (RUET)**.

## User Roles (3 Simple Roles)
1. **Patient (`patient`)** — Sign up / sign in on the front page, update profile, book doctor appointments, choose visit type & discount, view/cancel appointments & bills.
2. **Doctor (`doctor`)** — Sign up / sign in on the front page, manage specialty/room, view assigned patient appointments, and mark visits `COMPLETED` or `CANCELLED`.
3. **Admin (`admin`)** — Add new doctors (with login credentials), view all registered users & appointments, mark appointments `COMPLETED`, and view total clinic revenue.

## 5 Functional Modules
1. **User Authentication & Profile** (`users` table in `clinic.db`)
2. **Doctor Directory & Live Slot Conflict Check** (`doctors` table, `/api/availability`)
3. **Appointment Booking, Receipts & Cancellation** (`appointments` table, `/appointments/<id>/receipt`)
4. **Fee Calculation & Billing** (`bills` table)
5. **Doctor Queue, Admin Summary & CSV Export** (`EmailService`, `/doctor`, `/admin`, `/admin/export.csv`)

## 3 Design Patterns Used
- **Factory Method (Creational)** — `VisitFactory` (`StandardVisit`, `FollowUpVisit`, `EmergencyVisit`) in `app/patterns.py`
- **Strategy (Behavioral)** — `DiscountStrategy` (`NoDiscount`, `StudentDiscount`, `SeniorDiscount`) in `app/patterns.py`
- **Facade (Structural)** — `BookingFacade` in `app/services.py`

## Version Control & CI Practice
- **GitHub Pull Requests, Issues & Releases** workflow + **GitHub Actions CI** (`.github/workflows/ci.yml`).

## Run Locally
```powershell
python app.py
```
Open **http://127.0.0.1:5000**

## Run Tests & Coverage
```powershell
python run_tests.py
```
