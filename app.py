import math
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, render_template, redirect, url_for, request, flash, abort
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()
login_manager = LoginManager()


def create_app(config=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "change-me-in-production"
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///loans.db"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    if config:
        app.config.update(config)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"

    from app import auth_bp, customer_bp, admin_bp  # noqa: F401

    app.register_blueprint(auth_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")

    with app.app_context():
        db.create_all()
        _seed_admin()

    return app


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(20))
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    loans = db.relationship("Loan", foreign_keys="Loan.user_id", backref="borrower", lazy=True)

    # Required by Flask-Login
    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


LOAN_TYPES = {
    "personal": {"label": "Personal Loan", "rate": 12.0},
    "business": {"label": "Business Loan", "rate": 10.0},
    "mortgage": {"label": "Mortgage Loan", "rate": 8.0},
    "auto": {"label": "Auto Loan", "rate": 9.0},
    "student": {"label": "Student Loan", "rate": 7.0},
}

LOAN_STATUSES = {
    "pending": "Pending Review",
    "approved": "Approved",
    "rejected": "Rejected",
    "active": "Active",
    "completed": "Completed",
    "defaulted": "Defaulted",
}


class Loan(db.Model):
    __tablename__ = "loans"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    loan_type = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    interest_rate = db.Column(db.Float, nullable=False)
    term_months = db.Column(db.Integer, nullable=False)
    purpose = db.Column(db.Text)
    status = db.Column(db.String(20), default="pending")
    monthly_payment = db.Column(db.Float)
    total_interest = db.Column(db.Float)
    total_amount = db.Column(db.Float)
    amount_paid = db.Column(db.Float, default=0.0)
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    approved_at = db.Column(db.DateTime)
    rejection_reason = db.Column(db.Text)

    payments = db.relationship("Payment", backref="loan", lazy=True, cascade="all, delete-orphan")
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])

    def calculate_financials(self):
        """Compute monthly payment and totals using the amortisation formula."""
        r = self.interest_rate / 100 / 12  # monthly interest rate
        n = self.term_months
        p = self.amount
        if r == 0:
            monthly = p / n
        else:
            monthly = p * r * (1 + r) ** n / ((1 + r) ** n - 1)
        self.monthly_payment = round(monthly, 2)
        self.total_amount = round(monthly * n, 2)
        self.total_interest = round(self.total_amount - p, 2)

    @property
    def remaining_balance(self):
        return round(max(self.total_amount - self.amount_paid, 0), 2)

    @property
    def is_overdue(self):
        if self.status != "active":
            return False
        if not self.approved_at:
            return False
        months_elapsed = (datetime.now(timezone.utc).replace(tzinfo=None) - self.approved_at).days // 30
        expected_paid = min(months_elapsed * self.monthly_payment, self.total_amount)
        return self.amount_paid < expected_paid

    @property
    def progress_pct(self):
        if not self.total_amount:
            return 0
        return round(self.amount_paid / self.total_amount * 100, 1)

    @property
    def status_badge(self):
        colors = {
            "pending": "warning",
            "approved": "info",
            "rejected": "danger",
            "active": "primary",
            "completed": "success",
            "defaulted": "dark",
        }
        return colors.get(self.status, "secondary")

    @property
    def loan_type_label(self):
        return LOAN_TYPES.get(self.loan_type, {}).get("label", self.loan_type.title())


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey("loans.id"), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    notes = db.Column(db.Text)


# ---------------------------------------------------------------------------
# Flask-Login loader
# ---------------------------------------------------------------------------

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ---------------------------------------------------------------------------
# Admin seed
# ---------------------------------------------------------------------------

def _seed_admin():
    if not User.query.filter_by(username="admin").first():
        admin = User(
            username="admin",
            email="admin@buyisatech.com",
            first_name="Admin",
            last_name="User",
            is_admin=True,
        )
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.commit()


# ---------------------------------------------------------------------------
# Decorators
# ---------------------------------------------------------------------------

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return decorated


# ---------------------------------------------------------------------------
# Auth Blueprint
# ---------------------------------------------------------------------------
from flask import Blueprint  # noqa: E402

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/")
def index():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("customer.dashboard"))
    return render_template("index.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("customer.dashboard"))
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        errors = []
        if not all([first_name, last_name, username, email, password]):
            errors.append("All required fields must be filled.")
        if password != confirm:
            errors.append("Passwords do not match.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if User.query.filter_by(username=username).first():
            errors.append("Username already taken.")
        if User.query.filter_by(email=email).first():
            errors.append("Email already registered.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", form=request.form)

        user = User(
            first_name=first_name,
            last_name=last_name,
            username=username,
            email=email,
            phone=phone,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash("Account created! Please log in.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form={})


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("auth.index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            next_page = request.args.get("next")
            # Validate the redirect target is a safe relative URL (no scheme/netloc)
            # to prevent open-redirect attacks.
            if next_page:
                from urllib.parse import urlparse
                parsed = urlparse(next_page)
                if parsed.scheme or parsed.netloc:
                    next_page = None
            flash(f"Welcome back, {user.first_name}!", "success")
            if user.is_admin:
                return redirect(next_page or url_for("admin.dashboard"))
            return redirect(next_page or url_for("customer.dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.index"))


# ---------------------------------------------------------------------------
# Customer Blueprint
# ---------------------------------------------------------------------------

customer_bp = Blueprint("customer", __name__, url_prefix="/customer")


@customer_bp.route("/dashboard")
@login_required
def dashboard():
    loans = Loan.query.filter_by(user_id=current_user.id).order_by(Loan.created_at.desc()).all()
    active_loans = [l for l in loans if l.status == "active"]
    total_borrowed = sum(l.amount for l in loans if l.status in ("active", "completed"))
    total_paid = sum(l.amount_paid for l in loans)
    return render_template(
        "customer/dashboard.html",
        loans=loans,
        active_loans=active_loans,
        total_borrowed=total_borrowed,
        total_paid=total_paid,
    )


@customer_bp.route("/loans")
@login_required
def loans():
    status_filter = request.args.get("status", "")
    query = Loan.query.filter_by(user_id=current_user.id)
    if status_filter:
        query = query.filter_by(status=status_filter)
    all_loans = query.order_by(Loan.created_at.desc()).all()
    return render_template(
        "customer/loans.html",
        loans=all_loans,
        status_filter=status_filter,
        statuses=LOAN_STATUSES,
    )


@customer_bp.route("/loans/apply", methods=["GET", "POST"])
@login_required
def apply_loan():
    if request.method == "POST":
        loan_type = request.form.get("loan_type", "").strip()
        amount_str = request.form.get("amount", "").strip()
        term_str = request.form.get("term_months", "").strip()
        purpose = request.form.get("purpose", "").strip()

        errors = []
        if loan_type not in LOAN_TYPES:
            errors.append("Invalid loan type.")
        try:
            amount = float(amount_str)
            if amount <= 0:
                raise ValueError
        except ValueError:
            errors.append("Amount must be a positive number.")
            amount = 0
        try:
            term_months = int(term_str)
            if term_months < 1 or term_months > 360:
                raise ValueError
        except ValueError:
            errors.append("Loan term must be between 1 and 360 months.")
            term_months = 0

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("customer/apply_loan.html", loan_types=LOAN_TYPES, form=request.form)

        interest_rate = LOAN_TYPES[loan_type]["rate"]
        loan = Loan(
            user_id=current_user.id,
            loan_type=loan_type,
            amount=amount,
            interest_rate=interest_rate,
            term_months=term_months,
            purpose=purpose,
        )
        loan.calculate_financials()
        db.session.add(loan)
        db.session.commit()
        flash("Loan application submitted successfully!", "success")
        return redirect(url_for("customer.loan_detail", loan_id=loan.id))
    return render_template("customer/apply_loan.html", loan_types=LOAN_TYPES, form={})


@customer_bp.route("/loans/<int:loan_id>")
@login_required
def loan_detail(loan_id):
    loan = Loan.query.filter_by(id=loan_id, user_id=current_user.id).first_or_404()
    payments = Payment.query.filter_by(loan_id=loan_id).order_by(Payment.payment_date.desc()).all()
    return render_template("customer/loan_detail.html", loan=loan, payments=payments)


@customer_bp.route("/loans/<int:loan_id>/pay", methods=["POST"])
@login_required
def make_payment(loan_id):
    loan = Loan.query.filter_by(id=loan_id, user_id=current_user.id).first_or_404()
    if loan.status != "active":
        flash("Payments can only be made on active loans.", "danger")
        return redirect(url_for("customer.loan_detail", loan_id=loan_id))

    amount_str = request.form.get("amount", "").strip()
    notes = request.form.get("notes", "").strip()
    try:
        amount = float(amount_str)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Payment amount must be a positive number.", "danger")
        return redirect(url_for("customer.loan_detail", loan_id=loan_id))

    if amount > loan.remaining_balance:
        amount = loan.remaining_balance

    payment = Payment(loan_id=loan_id, amount=amount, notes=notes)
    loan.amount_paid = round(loan.amount_paid + amount, 2)
    db.session.add(payment)

    if loan.remaining_balance <= 0:
        loan.status = "completed"
        flash(f"Payment of ₦{amount:,.2f} recorded. Congratulations, your loan is fully paid!", "success")
    else:
        flash(f"Payment of ₦{amount:,.2f} recorded successfully.", "success")

    db.session.commit()
    return redirect(url_for("customer.loan_detail", loan_id=loan_id))


# ---------------------------------------------------------------------------
# Admin Blueprint
# ---------------------------------------------------------------------------

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    total_users = User.query.filter_by(is_admin=False).count()
    total_loans = Loan.query.count()
    pending_loans = Loan.query.filter_by(status="pending").count()
    active_loans = Loan.query.filter_by(status="active").count()
    total_disbursed = db.session.query(db.func.sum(Loan.amount)).filter(
        Loan.status.in_(["active", "completed"])
    ).scalar() or 0
    total_collected = db.session.query(db.func.sum(Loan.amount_paid)).scalar() or 0
    recent_loans = Loan.query.order_by(Loan.created_at.desc()).limit(10).all()
    return render_template(
        "admin/dashboard.html",
        total_users=total_users,
        total_loans=total_loans,
        pending_loans=pending_loans,
        active_loans=active_loans,
        total_disbursed=total_disbursed,
        total_collected=total_collected,
        recent_loans=recent_loans,
    )


@admin_bp.route("/loans")
@login_required
@admin_required
def loans():
    status_filter = request.args.get("status", "")
    query = Loan.query
    if status_filter:
        query = query.filter_by(status=status_filter)
    all_loans = query.order_by(Loan.created_at.desc()).all()
    return render_template(
        "admin/loans.html",
        loans=all_loans,
        status_filter=status_filter,
        statuses=LOAN_STATUSES,
    )


@admin_bp.route("/loans/<int:loan_id>")
@login_required
@admin_required
def loan_detail(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    payments = Payment.query.filter_by(loan_id=loan_id).order_by(Payment.payment_date.desc()).all()
    return render_template("admin/loan_detail.html", loan=loan, payments=payments)


@admin_bp.route("/loans/<int:loan_id>/approve", methods=["POST"])
@login_required
@admin_required
def approve_loan(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    if loan.status != "pending":
        flash("Only pending loans can be approved.", "warning")
        return redirect(url_for("admin.loan_detail", loan_id=loan_id))

    rate_str = request.form.get("interest_rate", "").strip()
    try:
        rate = float(rate_str)
        if rate <= 0:
            raise ValueError
        loan.interest_rate = rate
        loan.calculate_financials()
    except ValueError:
        flash("Invalid interest rate.", "danger")
        return redirect(url_for("admin.loan_detail", loan_id=loan_id))

    loan.status = "active"
    loan.approved_by_id = current_user.id
    loan.approved_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    flash(f"Loan #{loan_id} approved and activated.", "success")
    return redirect(url_for("admin.loan_detail", loan_id=loan_id))


@admin_bp.route("/loans/<int:loan_id>/reject", methods=["POST"])
@login_required
@admin_required
def reject_loan(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    if loan.status != "pending":
        flash("Only pending loans can be rejected.", "warning")
        return redirect(url_for("admin.loan_detail", loan_id=loan_id))

    reason = request.form.get("reason", "").strip()
    loan.status = "rejected"
    loan.rejection_reason = reason
    loan.approved_by_id = current_user.id
    loan.approved_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    flash(f"Loan #{loan_id} has been rejected.", "info")
    return redirect(url_for("admin.loan_detail", loan_id=loan_id))


@admin_bp.route("/users")
@login_required
@admin_required
def users():
    all_users = User.query.filter_by(is_admin=False).order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=all_users)


@admin_bp.route("/users/<int:user_id>")
@login_required
@admin_required
def user_detail(user_id):
    user = db.get_or_404(User, user_id)
    loans = Loan.query.filter_by(user_id=user_id).order_by(Loan.created_at.desc()).all()
    return render_template("admin/user_detail.html", user=user, loans=loans)


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------

def _register_error_handlers(app):
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    application = create_app()
    _register_error_handlers(application)
    application.run(debug=False)
