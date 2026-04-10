# BuyisaTech – Loan Management System

A web-based Loan Management System built with **Python / Flask** and **SQLite**. It supports customer self-service (loan applications, repayments) and an admin back-office (approval, rejection, dashboards).

---

## Features

| Area | Features |
|---|---|
| **Authentication** | Customer registration, login/logout, admin seeded automatically |
| **Loan Products** | Personal (12%), Business (10%), Mortgage (8%), Auto (9%), Student (7%) |
| **Customer Portal** | Apply for loans, live amortisation preview, view loan detail, make repayments, track progress |
| **Admin Back-Office** | Dashboard with KPIs, approve/reject loans (with custom rate), view all customers & loans |
| **Financials** | Amortisation formula for monthly payments, total interest, remaining balance, overdue detection |

---

## Quick Start

### 1. Clone & install

```bash
git clone https://github.com/oluwatosindot/buyisatech.git
cd buyisatech
pip install -r requirements.txt
```

### 2. Run

```bash
python app.py
```

Open <http://127.0.0.1:5000> in your browser.

### 3. Default admin credentials

| Field | Value |
|-------|-------|
| Username | `admin` |
| Password | `admin123` |

> **Important:** change the admin password and the `SECRET_KEY` in `app.py` before deploying to production.

---

## Project Structure

```
buyisatech/
├── app.py                  # Flask application (models, blueprints, routes)
├── requirements.txt
├── static/
│   ├── css/style.css
│   └── js/main.js
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── auth/               # login.html, register.html
│   ├── customer/           # dashboard, loans, apply_loan, loan_detail
│   ├── admin/              # dashboard, loans, loan_detail, users, user_detail
│   └── errors/             # 403.html, 404.html
└── tests/
    └── test_app.py         # 34 pytest tests
```

---

## Running Tests

```bash
pytest tests/ -v
```

All 34 tests should pass.

---

## Loan Flow

```
Customer applies → status: pending
Admin approves  → status: active   (custom interest rate applied)
Admin rejects   → status: rejected
Customer repays → status: active   (progress tracked)
Fully repaid    → status: completed
```

---

## Technology Stack

- **Backend:** Python 3.12, Flask 3.0, Flask-SQLAlchemy 3.1, Flask-Login 0.6
- **Database:** SQLite (file `instance/loans.db`)
- **Frontend:** Bootstrap 5.3, Bootstrap Icons
- **Tests:** pytest, pytest-flask
