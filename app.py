"""
BANKNEXUS AI – Cloud-Based Banking Data Analytics and Reporting System
Backend powered by Flask + Boto3 (Amazon DynamoDB & Amazon SNS).

Security:
- Never hardcodes AWS access keys or secret keys.
- Uses Boto3's default credential provider chain (IAM Role / EC2 Instance Profile).
- Uses environment variables only for non-secret configuration (region, table names, SNS topic ARN).
- Supports automatic fallback to persistent Local Demo Mode (instance/demo_data.json).
"""

import csv
import io
import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from flask import (
    Flask,
    Response,
    jsonify,
    render_template,
    request,
    session,
)
from werkzeug.security import check_password_hash, generate_password_hash
import tempfile

# ---------------------------------------------------------------------------
# App & Non-Secret AWS Configuration
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Vercel's deployed application directory is read-only.
# /tmp is writable but ephemeral; use DynamoDB for persistent production data.
INSTANCE_DIR = os.path.join(tempfile.gettempdir(), "banknexus-instance")
DEMO_DATA_PATH = os.path.join(INSTANCE_DIR, "demo_data.json")
os.makedirs(INSTANCE_DIR, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["JSON_SORT_KEYS"] = False

AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
USE_AWS_ENV = os.environ.get("USE_AWS", "auto").lower()  # "true", "false", or "auto"
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")

TABLES = {
    "customers": os.environ.get("DYNAMODB_CUSTOMERS_TABLE", "BankNexusCustomers"),
    "accounts": os.environ.get("DYNAMODB_ACCOUNTS_TABLE", "BankNexusAccounts"),
    "transactions": os.environ.get("DYNAMODB_TRANSACTIONS_TABLE", "BankNexusTransactions"),
    "fraud_alerts": os.environ.get("DYNAMODB_FRAUD_ALERTS_TABLE", "BankNexusFraudAlerts"),
    "loans": os.environ.get("DYNAMODB_LOANS_TABLE", "BankNexusLoans"),
    "notifications": os.environ.get("DYNAMODB_NOTIFICATIONS_TABLE", "BankNexusNotifications"),
}

_data_lock = threading.Lock()
_aws_mode = False
_dynamodb = None
_sns_client = None


def _init_aws():
    """Initialize Boto3 clients using default credential chain (IAM role on EC2)."""
    global _aws_mode, _dynamodb, _sns_client
    if USE_AWS_ENV == "false":
        _aws_mode = False
        return
    try:
        sts = boto3.client("sts", region_name=AWS_REGION)
        sts.get_caller_identity()
        _dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
        _sns_client = boto3.client("sns", region_name=AWS_REGION)
        # Verify at least one table is reachable
        _dynamodb.Table(TABLES["customers"]).load()
        _aws_mode = True
    except (NoCredentialsError, ClientError, BotoCoreError, Exception):
        _aws_mode = False
        _dynamodb = None
        _sns_client = None


_init_aws()


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Realistic Seed Data for Local Demo Mode
# ---------------------------------------------------------------------------
def _build_seed_data():
    now = datetime.now(timezone.utc)

    def ts(days_ago, hours=10):
        return (now - timedelta(days=days_ago, hours=hours)).isoformat()

    customers = [
        {
            "customer_id": "CUST-1001",
            "name": "Arjun Mehta",
            "email": "arjun.mehta@banknexus.ai",
            "password_hash": generate_password_hash("demo123"),
            "role": "customer",
            "phone": "+91 98201 44510",
            "segment": "Platinum Wealth",
            "kyc_status": "Verified",
            "created_at": ts(180),
            "last_login": ts(0, 1),
        },
        {
            "customer_id": "CUST-1002",
            "name": "Priya Sharma",
            "email": "priya.sharma@banknexus.ai",
            "password_hash": generate_password_hash("demo123"),
            "role": "customer",
            "phone": "+91 98112 77320",
            "segment": "Private Banking",
            "kyc_status": "Verified",
            "created_at": ts(140),
            "last_login": ts(1, 3),
        },
        {
            "customer_id": "CUST-1003",
            "name": "Rahul Verma",
            "email": "rahul.verma@banknexus.ai",
            "password_hash": generate_password_hash("demo123"),
            "role": "customer",
            "phone": "+91 97400 11298",
            "segment": "Retail Plus",
            "kyc_status": "Pending Review",
            "created_at": ts(60),
            "last_login": ts(2, 5),
        },
        {
            "customer_id": "ADMIN-0001",
            "name": "Dr. Kavita Nair",
            "email": "admin@banknexus.ai",
            "password_hash": generate_password_hash("admin123"),
            "role": "admin",
            "phone": "+91 98450 99001",
            "segment": "Risk & Compliance",
            "kyc_status": "Verified",
            "created_at": ts(365),
            "last_login": ts(0, 0),
        },
    ]

    accounts = [
        {
            "account_id": "ACC-900101",
            "customer_id": "CUST-1001",
            "account_number": "BNX-4821-9001-01",
            "account_type": "Savings",
            "balance": 845250.50,
            "currency": "INR",
            "status": "Active",
            "branch": "Mumbai HQ - BKC",
            "interest_rate": 4.25,
            "created_at": ts(180),
        },
        {
            "account_id": "ACC-900102",
            "customer_id": "CUST-1001",
            "account_number": "BNX-4821-9001-02",
            "account_type": "Checking",
            "balance": 218400.00,
            "currency": "INR",
            "status": "Active",
            "branch": "Mumbai HQ - BKC",
            "interest_rate": 1.50,
            "created_at": ts(150),
        },
        {
            "account_id": "ACC-900201",
            "customer_id": "CUST-1002",
            "account_number": "BNX-7734-9002-01",
            "account_type": "Savings",
            "balance": 1420900.75,
            "currency": "INR",
            "status": "Active",
            "branch": "Bengaluru Cyber Park",
            "interest_rate": 4.50,
            "created_at": ts(140),
        },
        {
            "account_id": "ACC-900301",
            "customer_id": "CUST-1003",
            "account_number": "BNX-3109-9003-01",
            "account_type": "Fixed Deposit",
            "balance": 510000.00,
            "currency": "INR",
            "status": "Active",
            "branch": "Delhi Connaught Hub",
            "interest_rate": 7.15,
            "created_at": ts(60),
        },
    ]

    transactions = [
        {
            "transaction_id": "TXN-5001",
            "account_id": "ACC-900101",
            "customer_id": "CUST-1001",
            "type": "deposit",
            "category": "Salary",
            "amount": 185000.00,
            "counterparty": "TechNova Global Pvt Ltd",
            "description": "Monthly salary credit",
            "status": "Completed",
            "risk_score": 4,
            "flagged": False,
            "timestamp": ts(28),
        },
        {
            "transaction_id": "TXN-5002",
            "account_id": "ACC-900101",
            "customer_id": "CUST-1001",
            "type": "withdrawal",
            "category": "Housing",
            "amount": 42000.00,
            "counterparty": "Oberoi Realty Rentals",
            "description": "Monthly apartment lease",
            "status": "Completed",
            "risk_score": 8,
            "flagged": False,
            "timestamp": ts(24),
        },
        {
            "transaction_id": "TXN-5003",
            "account_id": "ACC-900102",
            "customer_id": "CUST-1001",
            "type": "withdrawal",
            "category": "Shopping",
            "amount": 16500.00,
            "counterparty": "Croma Electronics",
            "description": "Smartwatch purchase",
            "status": "Completed",
            "risk_score": 14,
            "flagged": False,
            "timestamp": ts(18),
        },
        {
            "transaction_id": "TXN-5004",
            "account_id": "ACC-900101",
            "customer_id": "CUST-1001",
            "type": "withdrawal",
            "category": "Investments",
            "amount": 50000.00,
            "counterparty": "Nippon Nifty 50 ETF",
            "description": "Systematic investment plan",
            "status": "Completed",
            "risk_score": 6,
            "flagged": False,
            "timestamp": ts(12),
        },
        {
            "transaction_id": "TXN-5005",
            "account_id": "ACC-900102",
            "customer_id": "CUST-1001",
            "type": "withdrawal",
            "category": "Travel",
            "amount": 28900.00,
            "counterparty": "IndiGo Airlines",
            "description": "Round-trip business travel",
            "status": "Completed",
            "risk_score": 21,
            "flagged": False,
            "timestamp": ts(7),
        },
        {
            "transaction_id": "TXN-5006",
            "account_id": "ACC-900101",
            "customer_id": "CUST-1001",
            "type": "transfer",
            "category": "Wire Transfer",
            "amount": 165000.00,
            "counterparty": "Offshore Digital Exchange",
            "description": "Large cross-border transfer",
            "status": "Flagged",
            "risk_score": 88,
            "flagged": True,
            "timestamp": ts(2),
        },
        {
            "transaction_id": "TXN-5007",
            "account_id": "ACC-900201",
            "customer_id": "CUST-1002",
            "type": "deposit",
            "category": "Dividends",
            "amount": 94000.00,
            "counterparty": "BlueChip Equity Fund",
            "description": "Quarterly dividend payout",
            "status": "Completed",
            "risk_score": 5,
            "flagged": False,
            "timestamp": ts(10),
        },
        {
            "transaction_id": "TXN-5008",
            "account_id": "ACC-900201",
            "customer_id": "CUST-1002",
            "type": "withdrawal",
            "category": "Dining",
            "amount": 8450.00,
            "counterparty": "The Taj Fine Dining",
            "description": "Client dinner",
            "status": "Completed",
            "risk_score": 11,
            "flagged": False,
            "timestamp": ts(4),
        },
        {
            "transaction_id": "TXN-5009",
            "account_id": "ACC-900301",
            "customer_id": "CUST-1003",
            "type": "transfer",
            "category": "High-Value Transfer",
            "amount": 125000.00,
            "counterparty": "Unknown Merchant LLC",
            "description": "Unusual night-time debit attempt",
            "status": "Flagged",
            "risk_score": 79,
            "flagged": True,
            "timestamp": ts(1),
        },
        {
            "transaction_id": "TXN-5010",
            "account_id": "ACC-900101",
            "customer_id": "CUST-1001",
            "type": "deposit",
            "category": "Refund",
            "amount": 12400.00,
            "counterparty": "MakeMyTrip",
            "description": "Hotel cancellation refund",
            "status": "Completed",
            "risk_score": 3,
            "flagged": False,
            "timestamp": ts(0, 4),
        },
    ]

    fraud_alerts = [
        {
            "alert_id": "ALT-7001",
            "transaction_id": "TXN-5006",
            "customer_id": "CUST-1001",
            "account_id": "ACC-900101",
            "risk_score": 88,
            "severity": "Critical",
            "reason": "High-value cross-border wire exceeds 150K threshold & new counterparty",
            "status": "Open",
            "reviewer_notes": "",
            "created_at": ts(2),
        },
        {
            "alert_id": "ALT-7002",
            "transaction_id": "TXN-5009",
            "customer_id": "CUST-1003",
            "account_id": "ACC-900301",
            "risk_score": 79,
            "severity": "High",
            "reason": "Velocity spike & unknown offshore merchant category",
            "status": "Investigating",
            "reviewer_notes": "Awaiting customer callback verification",
            "created_at": ts(1),
        },
    ]

    loans = [
        {
            "loan_id": "LN-3001",
            "customer_id": "CUST-1001",
            "loan_type": "Home Loan",
            "principal": 3500000.00,
            "interest_rate": 8.4,
            "tenure_months": 240,
            "emi": 30152.71,
            "status": "Approved",
            "purpose": "Primary residence in Mumbai",
            "created_at": ts(90),
        },
        {
            "loan_id": "LN-3002",
            "customer_id": "CUST-1002",
            "loan_type": "EV Auto Loan",
            "principal": 1400000.00,
            "interest_rate": 8.9,
            "tenure_months": 60,
            "emi": 28996.46,
            "status": "Pending",
            "purpose": "Electric SUV purchase",
            "created_at": ts(5),
        },
    ]

    notifications = [
        {
            "notification_id": "NTF-1001",
            "customer_id": "CUST-1001",
            "event_type": "HIGH_RISK_TRANSACTION",
            "subject": "BANKNEXUS Fraud Alert: TXN-5006 Flagged",
            "message": "Transaction TXN-5006 for INR 165,000.00 was flagged with Risk Score 88/100.",
            "channel": "SNS Simulation",
            "status": "Delivered (Local)",
            "created_at": ts(2),
        },
        {
            "notification_id": "NTF-1002",
            "customer_id": "CUST-1003",
            "event_type": "HIGH_RISK_TRANSACTION",
            "subject": "BANKNEXUS Fraud Alert: TXN-5009 Flagged",
            "message": "Transaction TXN-5009 for INR 125,000.00 requires manual review.",
            "channel": "SNS Simulation",
            "status": "Delivered (Local)",
            "created_at": ts(1),
        },
        {
            "notification_id": "NTF-1003",
            "customer_id": "CUST-1001",
            "event_type": "SYSTEM_INFO",
            "subject": "Monthly Analytics Statement Ready",
            "message": "Your BANKNEXUS AI financial performance report is now available for download.",
            "channel": "SNS Simulation",
            "status": "Delivered (Local)",
            "created_at": ts(0, 6),
        },
    ]

    return {
        "customers": customers,
        "accounts": accounts,
        "transactions": transactions,
        "fraud_alerts": fraud_alerts,
        "loans": loans,
        "notifications": notifications,
    }


def _load_local():
    if not os.path.exists(DEMO_DATA_PATH):
        seed = _build_seed_data()
        with open(DEMO_DATA_PATH, "w", encoding="utf-8") as f:
            json.dump(seed, f, indent=2)
        return seed
    with open(DEMO_DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_local(data):
    with open(DEMO_DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ---------------------------------------------------------------------------
# Unified Data Access Layer (DynamoDB in AWS Mode | JSON in Local Demo Mode)
# ---------------------------------------------------------------------------
def db_list(collection):
    if _aws_mode and _dynamodb:
        try:
            table = _dynamodb.Table(TABLES[collection])
            resp = table.scan()
            items = resp.get("Items", [])
            return items
        except (ClientError, BotoCoreError) as e:
            raise RuntimeError(f"DynamoDB scan failed on {TABLES[collection]}: {e}")
    with _data_lock:
        return _load_local().get(collection, [])


def db_put(collection, item):
    if _aws_mode and _dynamodb:
        try:
            table = _dynamodb.Table(TABLES[collection])
            table.put_item(Item=item)
            return item
        except (ClientError, BotoCoreError) as e:
            raise RuntimeError(f"DynamoDB put_item failed on {TABLES[collection]}: {e}")
    with _data_lock:
        data = _load_local()
        pk_map = {
            "customers": "customer_id",
            "accounts": "account_id",
            "transactions": "transaction_id",
            "fraud_alerts": "alert_id",
            "loans": "loan_id",
            "notifications": "notification_id",
        }
        pk = pk_map[collection]
        items = data.setdefault(collection, [])
        idx = next((i for i, x in enumerate(items) if x.get(pk) == item.get(pk)), None)
        if idx is not None:
            items[idx] = item
        else:
            items.append(item)
        _save_local(data)
        return item


def send_sns_notification(event_type, subject, message, customer_id="ALL"):
    """Publish to Amazon SNS when in AWS mode with SNS_TOPIC_ARN; otherwise simulate locally."""
    notif = {
        "notification_id": f"NTF-{uuid.uuid4().hex[:6].upper()}",
        "customer_id": customer_id,
        "event_type": event_type,
        "subject": subject,
        "message": message,
        "channel": "Amazon SNS" if (_aws_mode and _sns_client and SNS_TOPIC_ARN) else "SNS Simulation",
        "status": "Pending",
        "created_at": now_iso(),
    }

    if _aws_mode and _sns_client and SNS_TOPIC_ARN:
        try:
            _sns_client.publish(
                TopicArn=SNS_TOPIC_ARN,
                Subject=subject[:100],
                Message=json.dumps({"event_type": event_type, "customer_id": customer_id, "message": message}),
            )
            notif["status"] = "Published to SNS"
        except (ClientError, BotoCoreError) as e:
            notif["status"] = f"SNS Error: {str(e)[:80]}"
    else:
        notif["status"] = "Delivered (Local)"
        app.logger.info("[SNS SIMULATION] %s | %s | %s", event_type, subject, message)

    db_put("notifications", notif)
    return notif


# ---------------------------------------------------------------------------
# Risk Scoring Engine & Helpers
# ---------------------------------------------------------------------------
def evaluate_risk(amount, category, counterparty, tx_type):
    """Rule-based risk-detection engine returning (score, severity, reasons)."""
    score = 5
    reasons = []
    amt = float(amount)

    if amt >= 150000:
        score += 55
        reasons.append("Transaction amount exceeds INR 150,000 high-value threshold")
    elif amt >= 75000:
        score += 30
        reasons.append("Elevated transaction value (> INR 75,000)")

    suspicious_keywords = ["offshore", "unknown", "crypto", "exchange", "unverified", "dark"]
    combined = f"{category} {counterparty}".lower()
    if any(k in combined for k in suspicious_keywords):
        score += 35
        reasons.append("Counterparty or category matches high-risk watchlist")

    if tx_type == "transfer" and amt >= 100000:
        score += 12
        reasons.append("Large outbound transfer pattern detected")

    score = min(score, 99)
    if score >= 80:
        severity = "Critical"
    elif score >= 65:
        severity = "High"
    elif score >= 40:
        severity = "Medium"
    else:
        severity = "Low"
    return score, severity, "; ".join(reasons) if reasons else "Normal transaction profile"


def calculate_emi(principal, annual_rate, tenure_months):
    p = float(principal)
    r = float(annual_rate) / (12 * 100)
    n = int(tenure_months)
    if n <= 0:
        return 0.0
    if r == 0:
        return round(p / n, 2)
    emi = p * r * ((1 + r) ** n) / (((1 + r) ** n) - 1)
    return round(emi, 2)


def sanitize_customer(c):
    return {k: v for k, v in c.items() if k != "password_hash"}


def get_current_user():
    cid = session.get("customer_id")
    if not cid:
        return None
    customers = db_list("customers")
    return next((c for c in customers if c["customer_id"] == cid), None)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        return fn(user, *args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        if user.get("role") != "admin":
            return jsonify({"error": "Administrator privileges required"}), 403
        return fn(user, *args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Web Page Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


# ---------------------------------------------------------------------------
# System Status & Architecture API
# ---------------------------------------------------------------------------
@app.route("/api/status")
def api_status():
    return jsonify({
        "app": "BANKNEXUS AI",
        "mode": "aws" if _aws_mode else "local_demo",
        "region": AWS_REGION,
        "tables": TABLES,
        "sns_configured": bool(_aws_mode and SNS_TOPIC_ARN),
        "authenticated": bool(session.get("customer_id")),
        "user": sanitize_customer(get_current_user()) if get_current_user() else None,
        "timestamp": now_iso(),
    })


@app.route("/api/public-stats")
def api_public_stats():
    customers = db_list("customers")
    accounts = db_list("accounts")
    txns = db_list("transactions")
    alerts = db_list("fraud_alerts")
    total_aum = sum(float(a.get("balance", 0)) for a in accounts)
    total_volume = sum(float(t.get("amount", 0)) for t in txns)
    open_alerts = sum(1 for a in alerts if a.get("status") in ("Open", "Investigating"))
    return jsonify({
        "total_customers": len([c for c in customers if c.get("role") == "customer"]),
        "total_accounts": len(accounts),
        "total_aum": round(total_aum, 2),
        "total_volume": round(total_volume, 2),
        "total_transactions": len(txns),
        "active_alerts": open_alerts,
        "uptime_pct": 99.98,
    })


# ---------------------------------------------------------------------------
# Authentication APIs
# ---------------------------------------------------------------------------
@app.route("/api/auth/register", methods=["POST"])
def api_register():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    phone = (payload.get("phone") or "+91 98000 00000").strip()

    if not name or not email or len(password) < 4:
        return jsonify({"error": "Name, valid email, and password (min 4 chars) are required"}), 400

    customers = db_list("customers")
    if any(c["email"].lower() == email for c in customers):
        return jsonify({"error": "An account with this email already exists"}), 409

    cid = f"CUST-{uuid.uuid4().hex[:6].upper()}"
    new_cust = {
        "customer_id": cid,
        "name": name,
        "email": email,
        "password_hash": generate_password_hash(password),
        "role": "customer",
        "phone": phone,
        "segment": "Digital Banking",
        "kyc_status": "Verified",
        "created_at": now_iso(),
        "last_login": now_iso(),
    }
    db_put("customers", new_cust)

    # Auto-provision a starter savings account
    acc_id = f"ACC-{uuid.uuid4().hex[:6].upper()}"
    starter_acc = {
        "account_id": acc_id,
        "customer_id": cid,
        "account_number": f"BNX-{uuid.uuid4().int % 8999 + 1000}-{uuid.uuid4().int % 8999 + 1000}",
        "account_type": "Savings",
        "balance": 50000.00,
        "currency": "INR",
        "status": "Active",
        "branch": "Digital Cloud Branch",
        "interest_rate": 4.25,
        "created_at": now_iso(),
    }
    db_put("accounts", starter_acc)

    send_sns_notification(
        "ACCOUNT_CREATED",
        f"Welcome to BANKNEXUS AI, {name}",
        f"Starter Savings account {starter_acc['account_number']} created with demo balance INR 50,000.00.",
        cid,
    )

    session["customer_id"] = cid
    return jsonify({"user": sanitize_customer(new_cust), "account": starter_acc}), 201


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    customers = db_list("customers")
    user = next((c for c in customers if c["email"].lower() == email), None)
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password"}), 401

    user["last_login"] = now_iso()
    db_put("customers", user)
    session["customer_id"] = user["customer_id"]
    return jsonify({"user": sanitize_customer(user)})


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out successfully"})


# ---------------------------------------------------------------------------
# Dashboard & Analytics API
# ---------------------------------------------------------------------------
@app.route("/api/dashboard")
@login_required
def api_dashboard(user):
    all_accounts = db_list("accounts")
    all_txns = db_list("transactions")
    all_alerts = db_list("fraud_alerts")
    all_loans = db_list("loans")
    all_notifs = db_list("notifications")

    if user["role"] == "admin":
        accounts = all_accounts
        txns = all_txns
        alerts = all_alerts
        loans = all_loans
        notifs = all_notifs
    else:
        cid = user["customer_id"]
        accounts = [a for a in all_accounts if a.get("customer_id") == cid]
        txns = [t for t in all_txns if t.get("customer_id") == cid]
        alerts = [f for f in all_alerts if f.get("customer_id") == cid]
        loans = [l for l in all_loans if l.get("customer_id") == cid]
        notifs = [n for n in all_notifs if n.get("customer_id") in (cid, "ALL")]

    txns_sorted = sorted(txns, key=lambda x: x.get("timestamp", ""), reverse=True)
    notifs_sorted = sorted(notifs, key=lambda x: x.get("created_at", ""), reverse=True)

    total_balance = sum(float(a.get("balance", 0)) for a in accounts)
    total_deposits = sum(float(t.get("amount", 0)) for t in txns if t.get("type") == "deposit")
    total_withdrawals = sum(
        float(t.get("amount", 0)) for t in txns if t.get("type") in ("withdrawal", "transfer")
    )

    category_totals = {}
    for t in txns:
        cat = t.get("category", "General")
        category_totals[cat] = round(category_totals.get(cat, 0) + float(t.get("amount", 0)), 2)

    return jsonify({
        "user": sanitize_customer(user),
        "summary": {
            "total_balance": round(total_balance, 2),
            "total_deposits": round(total_deposits, 2),
            "total_withdrawals": round(total_withdrawals, 2),
            "net_flow": round(total_deposits - total_withdrawals, 2),
            "account_count": len(accounts),
            "transaction_count": len(txns),
            "open_alerts": sum(1 for a in alerts if a.get("status") in ("Open", "Investigating")),
            "active_loans": len(loans),
        },
        "accounts": accounts,
        "transactions": txns_sorted,
        "fraud_alerts": sorted(alerts, key=lambda x: x.get("created_at", ""), reverse=True),
        "loans": sorted(loans, key=lambda x: x.get("created_at", ""), reverse=True),
        "notifications": notifs_sorted[:25],
        "category_breakdown": category_totals,
    })


# ---------------------------------------------------------------------------
# Accounts & Fund Transfers
# ---------------------------------------------------------------------------
@app.route("/api/accounts", methods=["POST"])
@login_required
def api_create_account(user):
    payload = request.get_json(silent=True) or {}
    acc_type = (payload.get("account_type") or "Savings").strip()
    branch = (payload.get("branch") or "Mumbai HQ - BKC").strip()
    initial_deposit = max(0.0, float(payload.get("initial_deposit") or 0))

    rate_map = {"Savings": 4.25, "Checking": 1.5, "Fixed Deposit": 7.15, "Business": 3.0}
    acc = {
        "account_id": f"ACC-{uuid.uuid4().hex[:6].upper()}",
        "customer_id": user["customer_id"],
        "account_number": f"BNX-{uuid.uuid4().int % 8999 + 1000}-{uuid.uuid4().int % 8999 + 1000}",
        "account_type": acc_type,
        "balance": round(initial_deposit, 2),
        "currency": "INR",
        "status": "Active",
        "branch": branch,
        "interest_rate": rate_map.get(acc_type, 3.5),
        "created_at": now_iso(),
    }
    db_put("accounts", acc)
    send_sns_notification(
        "ACCOUNT_CREATED",
        f"New {acc_type} Account Opened",
        f"Account {acc['account_number']} opened with initial balance INR {initial_deposit:,.2f}.",
        user["customer_id"],
    )
    return jsonify(acc), 201


@app.route("/api/transfers", methods=["POST"])
@login_required
def api_transfer(user):
    payload = request.get_json(silent=True) or {}
    from_acc_id = payload.get("from_account_id")
    to_account_number = (payload.get("to_account_number") or "").strip()
    counterparty = (payload.get("counterparty") or to_account_number or "Beneficiary").strip()
    category = (payload.get("category") or "Wire Transfer").strip()
    description = (payload.get("description") or "Fund transfer").strip()
    tx_type = payload.get("type") or "transfer"

    try:
        amount = round(float(payload.get("amount", 0)), 2)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid transfer amount"}), 400

    if amount <= 0:
        return jsonify({"error": "Transfer amount must be greater than zero"}), 400

    accounts = db_list("accounts")
    src = next((a for a in accounts if a["account_id"] == from_acc_id), None)
    if not src:
        return jsonify({"error": "Source account not found"}), 404
    if user["role"] != "admin" and src["customer_id"] != user["customer_id"]:
        return jsonify({"error": "You do not have access to this source account"}), 403
    if tx_type != "deposit" and float(src["balance"]) < amount:
        return jsonify({"error": "Insufficient balance in source account"}), 400

    # Update balance
    if tx_type == "deposit":
        src["balance"] = round(float(src["balance"]) + amount, 2)
    else:
        src["balance"] = round(float(src["balance"]) - amount, 2)
    db_put("accounts", src)

    # Credit destination if it's an internal BANKNEXUS account
    dest = next((a for a in accounts if a["account_number"] == to_account_number and a["account_id"] != from_acc_id), None)
    if dest and tx_type == "transfer":
        dest["balance"] = round(float(dest["balance"]) + amount, 2)
        db_put("accounts", dest)

    risk_score, severity, reason = evaluate_risk(amount, category, counterparty, tx_type)
    flagged = risk_score >= 65

    tx = {
        "transaction_id": f"TXN-{uuid.uuid4().hex[:6].upper()}",
        "account_id": src["account_id"],
        "customer_id": src["customer_id"],
        "type": tx_type,
        "category": category,
        "amount": amount,
        "counterparty": counterparty,
        "description": description,
        "status": "Flagged" if flagged else "Completed",
        "risk_score": risk_score,
        "flagged": flagged,
        "timestamp": now_iso(),
    }
    db_put("transactions", tx)

    alert = None
    if flagged:
        alert = {
            "alert_id": f"ALT-{uuid.uuid4().hex[:6].upper()}",
            "transaction_id": tx["transaction_id"],
            "customer_id": src["customer_id"],
            "account_id": src["account_id"],
            "risk_score": risk_score,
            "severity": severity,
            "reason": reason,
            "status": "Open",
            "reviewer_notes": "",
            "created_at": now_iso(),
        }
        db_put("fraud_alerts", alert)
        send_sns_notification(
            "HIGH_RISK_TRANSACTION",
            f"BANKNEXUS Fraud Alert: {tx['transaction_id']} Flagged",
            f"INR {amount:,.2f} to {counterparty} scored {risk_score}/100 ({severity}). {reason}",
            src["customer_id"],
        )
    else:
        send_sns_notification(
            "FUND_TRANSFER",
            f"Transaction Confirmed: {tx['transaction_id']}",
            f"{tx_type.title()} of INR {amount:,.2f} ({counterparty}) completed on {src['account_number']}.",
            src["customer_id"],
        )

    return jsonify({"transaction": tx, "account": src, "fraud_alert": alert}), 201


# ---------------------------------------------------------------------------
# Fraud Alert Review Workflow
# ---------------------------------------------------------------------------
@app.route("/api/fraud-alerts/<alert_id>/review", methods=["POST"])
@login_required
def api_review_alert(user, alert_id):
    payload = request.get_json(silent=True) or {}
    new_status = payload.get("status", "Resolved")
    notes = (payload.get("reviewer_notes") or "").strip()

    if new_status not in ("Open", "Investigating", "Resolved", "Escalated", "Cleared"):
        return jsonify({"error": "Invalid alert status"}), 400

    alerts = db_list("fraud_alerts")
    alert = next((a for a in alerts if a["alert_id"] == alert_id), None)
    if not alert:
        return jsonify({"error": "Fraud alert not found"}), 404

    alert["status"] = new_status
    alert["reviewer_notes"] = notes or f"Reviewed by {user['name']}"
    alert["reviewed_at"] = now_iso()
    db_put("fraud_alerts", alert)

    send_sns_notification(
        "FRAUD_ALERT_REVIEWED",
        f"Fraud Alert {alert_id} Updated: {new_status}",
        f"{user['name']} marked {alert_id} as {new_status}. Notes: {alert['reviewer_notes']}",
        alert["customer_id"],
    )
    return jsonify(alert)


# ---------------------------------------------------------------------------
# Loan Management & EMI Calculator
# ---------------------------------------------------------------------------
@app.route("/api/loans", methods=["POST"])
@login_required
def api_apply_loan(user):
    payload = request.get_json(silent=True) or {}
    loan_type = (payload.get("loan_type") or "Personal Loan").strip()
    purpose = (payload.get("purpose") or "Personal financial need").strip()
    try:
        principal = float(payload.get("principal", 0))
        tenure_months = int(payload.get("tenure_months", 36))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid principal or tenure"}), 400

    if principal < 10000 or tenure_months < 6:
        return jsonify({"error": "Minimum principal INR 10,000 and tenure 6 months"}), 400

    rate_map = {"Home Loan": 8.4, "EV Auto Loan": 8.9, "Personal Loan": 10.9, "Business Loan": 9.8}
    rate = rate_map.get(loan_type, 10.5)
    emi = calculate_emi(principal, rate, tenure_months)

    loan = {
        "loan_id": f"LN-{uuid.uuid4().hex[:6].upper()}",
        "customer_id": user["customer_id"],
        "loan_type": loan_type,
        "principal": round(principal, 2),
        "interest_rate": rate,
        "tenure_months": tenure_months,
        "emi": emi,
        "status": "Pending",
        "purpose": purpose,
        "created_at": now_iso(),
    }
    db_put("loans", loan)
    send_sns_notification(
        "LOAN_APPLICATION",
        f"Loan Application Submitted: {loan['loan_id']}",
        f"{loan_type} for INR {principal:,.2f} ({tenure_months} months, EMI INR {emi:,.2f}).",
        user["customer_id"],
    )
    return jsonify(loan), 201


@app.route("/api/loans/<loan_id>/status", methods=["POST"])
@admin_required
def api_update_loan_status(user, loan_id):
    payload = request.get_json(silent=True) or {}
    new_status = payload.get("status", "Approved")
    if new_status not in ("Approved", "Rejected", "Pending"):
        return jsonify({"error": "Invalid loan status"}), 400

    loans = db_list("loans")
    loan = next((l for l in loans if l["loan_id"] == loan_id), None)
    if not loan:
        return jsonify({"error": "Loan not found"}), 404

    loan["status"] = new_status
    db_put("loans", loan)
    send_sns_notification(
        "LOAN_STATUS_UPDATED",
        f"Loan {loan_id} {new_status}",
        f"Your {loan['loan_type']} application ({loan_id}) has been {new_status.lower()} by Risk & Compliance.",
        loan["customer_id"],
    )
    return jsonify(loan)


# ---------------------------------------------------------------------------
# AI Financial Assistant
# ---------------------------------------------------------------------------
@app.route("/api/ai-assistant", methods=["POST"])
@login_required
def api_ai_assistant(user):
    payload = request.get_json(silent=True) or {}
    question = (payload.get("message") or "").strip().lower()
    if not question:
        return jsonify({"error": "Please enter a question"}), 400

    all_accounts = db_list("accounts")
    all_txns = db_list("transactions")
    all_alerts = db_list("fraud_alerts")
    cid = user["customer_id"]

    accounts = all_accounts if user["role"] == "admin" else [a for a in all_accounts if a["customer_id"] == cid]
    txns = all_txns if user["role"] == "admin" else [t for t in all_txns if t["customer_id"] == cid]
    alerts = all_alerts if user["role"] == "admin" else [f for f in all_alerts if f["customer_id"] == cid]

    total_bal = sum(float(a["balance"]) for a in accounts)
    total_dep = sum(float(t["amount"]) for t in txns if t["type"] == "deposit")
    total_out = sum(float(t["amount"]) for t in txns if t["type"] in ("withdrawal", "transfer"))
    open_alerts = [a for a in alerts if a["status"] in ("Open", "Investigating")]

    if any(k in question for k in ["balance", "total", "money", "account"]):
        reply = (
            f"Your total liquid balance across {len(accounts)} active account(s) is "
            f"INR {total_bal:,.2f}. Total inflows recorded: INR {total_dep:,.2f}, "
            f"outflows: INR {total_out:,.2f}."
        )
    elif any(k in question for k in ["fraud", "risk", "alert", "suspicious"]):
        if open_alerts:
            top = open_alerts[0]
            reply = (
                f"You currently have {len(open_alerts)} active fraud alert(s). "
                f"Highest priority: {top['alert_id']} (Risk Score {top['risk_score']}/100 - {top['severity']}). "
                f"Reason: {top['reason']}."
            )
        else:
            reply = "Great news! There are no open suspicious transaction alerts on your profile."
    elif any(k in question for k in ["spend", "expense", "category", "saving"]):
        cats = {}
        for t in txns:
            if t["type"] != "deposit":
                cats[t["category"]] = cats.get(t["category"], 0) + float(t["amount"])
        if cats:
            top_cat = max(cats.items(), key=lambda x: x[1])
            reply = (
                f"Your top spending category is '{top_cat[0]}' at INR {top_cat[1]:,.2f}. "
                f"Consider keeping discretionary spending below 30% of your monthly inflows."
            )
        else:
            reply = "No outbound transactions recorded yet to analyze spending categories."
    elif any(k in question for k in ["aws", "cloud", "dynamodb", "sns", "iam", "ec2"]):
        reply = (
            f"BANKNEXUS AI runs on Amazon EC2 with Flask + Boto3. It uses Amazon DynamoDB "
            f"({len(TABLES)} tables), AWS IAM Instance Profiles (no hardcoded keys), and Amazon SNS "
            f"for event-driven risk alerts. Current runtime mode: {'AWS Live' if _aws_mode else 'Local Demo'}."
        )
    else:
        reply = (
            f"Hello {user['name'].split()[0]}! I analyzed your {len(txns)} transaction(s). "
            f"Total balance: INR {total_bal:,.2f}, open risk alerts: {len(open_alerts)}. "
            "Ask me about your balance, top spending category, fraud alerts, or AWS cloud architecture."
        )

    return jsonify({"reply": reply, "timestamp": now_iso()})


# ---------------------------------------------------------------------------
# Admin Monitoring API
# ---------------------------------------------------------------------------
@app.route("/api/admin/customers")
@admin_required
def api_admin_customers(user):
    customers = [sanitize_customer(c) for c in db_list("customers")]
    return jsonify({"customers": customers})


# ---------------------------------------------------------------------------
# CSV Statement Export
# ---------------------------------------------------------------------------
@app.route("/api/reports/export-csv")
@login_required
def api_export_csv(user):
    all_txns = db_list("transactions")
    txns = all_txns if user["role"] == "admin" else [t for t in all_txns if t["customer_id"] == user["customer_id"]]
    txns.sort(key=lambda x: x.get("timestamp", ""), reverse=True)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Transaction ID", "Timestamp", "Account ID", "Type", "Category", "Counterparty", "Amount (INR)", "Risk Score", "Status"])
    for t in txns:
        writer.writerow([
            t.get("transaction_id"),
            t.get("timestamp"),
            t.get("account_id"),
            t.get("type"),
            t.get("category"),
            t.get("counterparty"),
            f"{float(t.get('amount', 0)):.2f}",
            t.get("risk_score"),
            t.get("status"),
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=banknexus_statement.csv"},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
