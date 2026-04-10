"""Unit and integration tests for the BuyisaTech Loan Management System."""
import pytest
from app import create_app, db, User, Loan, Payment, LOAN_TYPES


@pytest.fixture
def app():
    application = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "WTF_CSRF_ENABLED": False,
            "SECRET_KEY": "test-secret",
        }
    )
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def register_user(client, username="testuser", password="password123",
                  email="test@example.com"):
    return client.post(
        "/register",
        data={
            "first_name": "Test",
            "last_name": "User",
            "username": username,
            "email": email,
            "phone": "+234 800 000 0001",
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )


def login_user(client, username="testuser", password="password123"):
    return client.post(
        "/login",
        data={"username": username, "password": password},
        follow_redirects=True,
    )


def login_admin(client):
    return login_user(client, username="admin", password="admin123")


# ---------------------------------------------------------------------------
# Auth tests
# ---------------------------------------------------------------------------

class TestAuth:
    def test_homepage_accessible(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        assert b"BuyisaTech" in resp.data

    def test_register_page_loads(self, client):
        resp = client.get("/register")
        assert resp.status_code == 200

    def test_login_page_loads(self, client):
        resp = client.get("/login")
        assert resp.status_code == 200

    def test_register_creates_user(self, client, app):
        resp = register_user(client)
        assert resp.status_code == 200
        with app.app_context():
            user = User.query.filter_by(username="testuser").first()
            assert user is not None
            assert user.email == "test@example.com"
            assert not user.is_admin

    def test_register_duplicate_username(self, client):
        register_user(client)
        resp = register_user(client, email="other@example.com")
        assert b"Username already taken" in resp.data

    def test_register_duplicate_email(self, client):
        register_user(client)
        resp = register_user(client, username="otheruser")
        assert b"Email already registered" in resp.data

    def test_register_password_mismatch(self, client):
        resp = client.post(
            "/register",
            data={
                "first_name": "A",
                "last_name": "B",
                "username": "ab",
                "email": "ab@x.com",
                "password": "pass1",
                "confirm_password": "pass2",
            },
            follow_redirects=True,
        )
        assert b"Passwords do not match" in resp.data

    def test_login_valid(self, client):
        register_user(client)
        resp = login_user(client)
        assert resp.status_code == 200
        assert b"Welcome back" in resp.data

    def test_login_invalid_password(self, client):
        register_user(client)
        resp = login_user(client, password="wrongpassword")
        assert b"Invalid username or password" in resp.data

    def test_logout(self, client):
        register_user(client)
        login_user(client)
        resp = client.get("/logout", follow_redirects=True)
        assert b"logged out" in resp.data

    def test_admin_seeded(self, app):
        with app.app_context():
            admin = User.query.filter_by(username="admin").first()
            assert admin is not None
            assert admin.is_admin

    def test_admin_login(self, client):
        resp = login_admin(client)
        assert resp.status_code == 200
        assert b"Admin Dashboard" in resp.data


# ---------------------------------------------------------------------------
# Customer tests
# ---------------------------------------------------------------------------

class TestCustomer:
    def _setup(self, client):
        register_user(client)
        login_user(client)

    def test_dashboard_requires_login(self, client):
        resp = client.get("/customer/dashboard", follow_redirects=True)
        assert b"Login" in resp.data

    def test_dashboard_accessible(self, client):
        self._setup(client)
        resp = client.get("/customer/dashboard")
        assert resp.status_code == 200
        assert b"Dashboard" in resp.data

    def test_loans_page(self, client):
        self._setup(client)
        resp = client.get("/customer/loans")
        assert resp.status_code == 200

    def test_apply_loan_page(self, client):
        self._setup(client)
        resp = client.get("/customer/loans/apply")
        assert resp.status_code == 200

    def test_apply_loan_creates_record(self, client, app):
        self._setup(client)
        resp = client.post(
            "/customer/loans/apply",
            data={
                "loan_type": "personal",
                "amount": "100000",
                "term_months": "12",
                "purpose": "Home renovation",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        with app.app_context():
            loan = Loan.query.first()
            assert loan is not None
            assert loan.amount == 100000
            assert loan.status == "pending"
            assert loan.loan_type == "personal"
            assert loan.monthly_payment is not None
            assert loan.monthly_payment > 0

    def test_apply_loan_invalid_type(self, client):
        self._setup(client)
        resp = client.post(
            "/customer/loans/apply",
            data={"loan_type": "invalid", "amount": "5000", "term_months": "6"},
            follow_redirects=True,
        )
        assert b"Invalid loan type" in resp.data

    def test_apply_loan_invalid_amount(self, client):
        self._setup(client)
        resp = client.post(
            "/customer/loans/apply",
            data={"loan_type": "personal", "amount": "-100", "term_months": "6"},
            follow_redirects=True,
        )
        assert b"positive number" in resp.data

    def test_loan_detail_accessible(self, client, app):
        self._setup(client)
        client.post(
            "/customer/loans/apply",
            data={"loan_type": "personal", "amount": "50000", "term_months": "6"},
            follow_redirects=True,
        )
        with app.app_context():
            loan = Loan.query.first()
            loan_id = loan.id
        resp = client.get(f"/customer/loans/{loan_id}")
        assert resp.status_code == 200

    def test_payment_on_pending_loan_rejected(self, client, app):
        self._setup(client)
        client.post(
            "/customer/loans/apply",
            data={"loan_type": "personal", "amount": "50000", "term_months": "6"},
            follow_redirects=True,
        )
        with app.app_context():
            loan_id = Loan.query.first().id
        resp = client.post(
            f"/customer/loans/{loan_id}/pay",
            data={"amount": "1000"},
            follow_redirects=True,
        )
        assert b"active loans" in resp.data or b"active" in resp.data.lower()


# ---------------------------------------------------------------------------
# Admin tests
# ---------------------------------------------------------------------------

class TestAdmin:
    def _setup_admin(self, client):
        login_admin(client)

    def _create_loan(self, client, app):
        """Register a customer and apply for a loan; return loan id."""
        register_user(client, username="customer1", email="cust1@x.com")
        login_user(client, username="customer1")
        client.post(
            "/customer/loans/apply",
            data={"loan_type": "business", "amount": "200000", "term_months": "24"},
            follow_redirects=True,
        )
        client.get("/logout")
        with app.app_context():
            return Loan.query.first().id

    def test_admin_dashboard(self, client):
        self._setup_admin(client)
        resp = client.get("/admin/dashboard")
        assert resp.status_code == 200
        assert b"Admin Dashboard" in resp.data

    def test_non_admin_blocked(self, client):
        register_user(client)
        login_user(client)
        resp = client.get("/admin/dashboard")
        assert resp.status_code == 403

    def test_admin_loans_list(self, client):
        self._setup_admin(client)
        resp = client.get("/admin/loans")
        assert resp.status_code == 200

    def test_admin_users_list(self, client):
        self._setup_admin(client)
        resp = client.get("/admin/users")
        assert resp.status_code == 200

    def test_approve_loan(self, client, app):
        loan_id = self._create_loan(client, app)
        self._setup_admin(client)
        resp = client.post(
            f"/admin/loans/{loan_id}/approve",
            data={"interest_rate": "10.0"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"approved" in resp.data.lower()
        with app.app_context():
            loan = db.session.get(Loan, loan_id)
            assert loan.status == "active"
            assert loan.approved_at is not None

    def test_reject_loan(self, client, app):
        loan_id = self._create_loan(client, app)
        self._setup_admin(client)
        resp = client.post(
            f"/admin/loans/{loan_id}/reject",
            data={"reason": "Insufficient credit history"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        with app.app_context():
            loan = db.session.get(Loan, loan_id)
            assert loan.status == "rejected"
            assert loan.rejection_reason == "Insufficient credit history"

    def test_approve_already_active_loan(self, client, app):
        loan_id = self._create_loan(client, app)
        self._setup_admin(client)
        client.post(
            f"/admin/loans/{loan_id}/approve",
            data={"interest_rate": "10.0"},
            follow_redirects=True,
        )
        # Try to approve again
        resp = client.post(
            f"/admin/loans/{loan_id}/approve",
            data={"interest_rate": "10.0"},
            follow_redirects=True,
        )
        assert b"Only pending loans" in resp.data

    def test_payment_completes_loan(self, client, app):
        """Full repayment should mark loan as completed."""
        loan_id = self._create_loan(client, app)
        # Approve
        self._setup_admin(client)
        client.post(
            f"/admin/loans/{loan_id}/approve",
            data={"interest_rate": "10.0"},
            follow_redirects=True,
        )
        client.get("/logout")
        # Pay off full balance
        login_user(client, username="customer1")
        with app.app_context():
            loan = db.session.get(Loan, loan_id)
            total = loan.total_amount
        resp = client.post(
            f"/customer/loans/{loan_id}/pay",
            data={"amount": str(total)},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        with app.app_context():
            loan = db.session.get(Loan, loan_id)
            assert loan.status == "completed"


# ---------------------------------------------------------------------------
# Loan financials tests
# ---------------------------------------------------------------------------

class TestLoanFinancials:
    def test_monthly_payment_calculation(self, app):
        with app.app_context():
            loan = Loan(
                user_id=1,
                loan_type="personal",
                amount=100_000,
                interest_rate=12.0,
                term_months=12,
            )
            loan.calculate_financials()
            # Amortisation: 12% p.a. = 1% monthly
            # PMT = 100000 * 0.01 * 1.01^12 / (1.01^12 - 1)
            import math
            r = 0.01
            n = 12
            expected = 100_000 * r * (1 + r) ** n / ((1 + r) ** n - 1)
            assert abs(loan.monthly_payment - round(expected, 2)) < 0.01
            assert loan.total_interest > 0
            assert abs(loan.total_amount - loan.monthly_payment * 12) < 0.02

    def test_zero_interest_calculation(self, app):
        with app.app_context():
            loan = Loan(
                user_id=1,
                loan_type="personal",
                amount=12_000,
                interest_rate=0.0,
                term_months=12,
            )
            loan.calculate_financials()
            assert loan.monthly_payment == 1000.0
            assert loan.total_interest == 0.0

    def test_remaining_balance(self, app):
        with app.app_context():
            loan = Loan(
                user_id=1,
                loan_type="personal",
                amount=50_000,
                interest_rate=10.0,
                term_months=12,
                amount_paid=0.0,
            )
            loan.calculate_financials()
            assert loan.remaining_balance == loan.total_amount
            loan.amount_paid = loan.total_amount
            assert loan.remaining_balance == 0.0

    def test_progress_percentage(self, app):
        with app.app_context():
            loan = Loan(
                user_id=1,
                loan_type="personal",
                amount=10_000,
                interest_rate=12.0,
                term_months=12,
                amount_paid=0.0,
            )
            loan.calculate_financials()
            half = loan.total_amount / 2
            loan.amount_paid = half
            assert abs(loan.progress_pct - 50.0) < 1.0

    def test_loan_type_labels(self, app):
        with app.app_context():
            for key, info in LOAN_TYPES.items():
                loan = Loan(
                    user_id=1,
                    loan_type=key,
                    amount=1000,
                    interest_rate=info["rate"],
                    term_months=12,
                )
                assert loan.loan_type_label == info["label"]
