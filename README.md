# CareBook — Simple Clinic Appointment & Billing App

A clean, beginner-friendly Flask + SQLite web application built for **CSE 3206 – Software Engineering Sessional (RUET)**.

## User Roles (3 Simple Roles)
1. **Patient (`patient`)** — Sign up / sign in on the front page, update profile, book doctor appointments, choose visit type & discount, view/cancel appointments & bills.
2. **Doctor (`doctor`)** — Sign up / sign in on the front page, manage specialty/room, view assigned patient appointments, and mark visits `COMPLETED` or `CANCELLED`.
3. **Admin (`admin`)** — Add new doctors (with login credentials), view all registered users & appointments, mark appointments `COMPLETED`, and view total clinic revenue.

### Sample Login Accounts
| Role | Email | Password | Phone |
| :--- | :--- | :--- | :--- |
| **Patients (0–9)** | `patient0@gmail.com` … `patient9@gmail.com` | `patient0` … `patient9` | `00000` … `99999` |
| **Doctors (0–9)** | `doctor0@gmail.com` … `doctor9@gmail.com` | `doctor0` … `doctor9` | `0000` … `9999` |
| **Admin** | `admin@clinic.com` | `admin123` | `01711-999999` |

## 5 Functional Modules
1. **User Authentication & Profile** (`users` table in `clinic.db`)
2. **Doctor Directory & Slot Conflict Check** (`doctors` table)
3. **Appointment Booking & Status** (`appointments` table)
4. **Fee Calculation & Billing** (`bills` table)
5. **Email Notifications & Admin Summary** (`EmailService` + `/admin` + `/api/summary`)

## 3 Design Patterns Used
- **Factory Method (Creational)** — `VisitFactory` (`StandardVisit`, `FollowUpVisit`, `EmergencyVisit`) in `app/patterns.py`
- **Strategy (Behavioral)** — `DiscountStrategy` (`NoDiscount`, `StudentDiscount`, `SeniorDiscount`) in `app/patterns.py`
- **Facade (Structural)** — `BookingFacade` in `app/services.py`

## New Tool (Self-Directed Learning)
- **OpenAPI 3.0 Spec** (`/openapi.json`, `/api/doctors`, `/api/summary`) + **GitHub Actions CI** (`.github/workflows/ci.yml`).

## Run Locally
```powershell
python app.py
```
Open **http://127.0.0.1:5000**

## Run Tests & Coverage
```powershell
python run_tests.py
```
