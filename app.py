import os
import sqlite3
import uuid
from pathlib import Path
from datetime import datetime
from functools import wraps
from io import BytesIO

from flask import Flask, g, redirect, render_template, request, session, url_for, jsonify, send_file
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

BASE_DIR = str(Path(__file__).resolve().parent)
DB_PATH = str(Path(BASE_DIR) / "bank.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("BANK_SECRET_KEY", "change-this-secret-key")
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 30000")
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        phone TEXT,
        password TEXT NOT NULL,
        account_number TEXT UNIQUE NOT NULL,
        upi_id TEXT UNIQUE NOT NULL,
        ifsc TEXT NOT NULL,
        balance REAL NOT NULL DEFAULT 0,
        card_number TEXT UNIQUE NOT NULL,
        card_status TEXT NOT NULL DEFAULT 'Active',
        pin TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Active',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        txn_id TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL,
        type TEXT NOT NULL,
        category TEXT,
        amount REAL NOT NULL,
        balance_after REAL NOT NULL,
        from_account TEXT,
        to_account TEXT,
        from_name TEXT,
        to_name TEXT,
        note TEXT,
        status TEXT NOT NULL DEFAULT 'Success',
        date TEXT NOT NULL,
        time TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)
    db.close()


def next_txn_id(db):
    year = datetime.now().strftime("%Y")
    row = db.execute(
        "SELECT COUNT(*) AS count FROM transactions WHERE txn_id LIKE ?",
        (f"TXN{year}%",),
    ).fetchone()
    counter = row["count"] + 1
    return f"TXN{year}{counter:05d}"


def card_number(seed):
    digits = "".join(str((int(seed) + i * 7) % 10) for i in range(16))
    return digits


def seed_database():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    meta = db.execute("SELECT value FROM meta WHERE key='sample_v2'").fetchone()
    if meta:
        db.close()
        return

    db.execute("DELETE FROM transactions")
    db.execute("DELETE FROM users")
    db.execute("DELETE FROM meta")
    db.commit()

    customers = [
        ("Rahul Sharma", "rahul@test.com", "9876501001", "5020001001", "rahul@trustvault", 50000),
        ("Priya Verma", "priya@test.com", "9876501002", "5020001002", "priya@trustvault", 30000),
        ("Amit Kumar", "amit@test.com", "9876501003", "5020001003", "amit@trustvault", 75000),
        ("Sneha Reddy", "sneha@test.com", "9876501004", "5020001004", "sneha@trustvault", 12500),
        ("Vikash Singh", "vikash@test.com", "9876501005", "5020001005", "vikash@trustvault", 100000),
    ]
    for i, (name, email, phone, account, upi, balance) in enumerate(customers, 1):
        db.execute("""
            INSERT OR IGNORE INTO users
            (name,email,phone,password,account_number,upi_id,ifsc,balance,card_number,card_status,pin,status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (name, email, phone, generate_password_hash("123456"), account, upi,
              "TVLT0001001", balance, card_number(str(i)), "Active", "1234", "Active",
              "2026-01-01 09:00:00"))

    rahul = db.execute("SELECT * FROM users WHERE account_number='5020001001'").fetchone()
    priya = db.execute("SELECT * FROM users WHERE account_number='5020001002'").fetchone()
    amit = db.execute("SELECT * FROM users WHERE account_number='5020001003'").fetchone()
    sneha = db.execute("SELECT * FROM users WHERE account_number='5020001004'").fetchone()
    vikash = db.execute("SELECT * FROM users WHERE account_number='5020001005'").fetchone()

    counter = 1
    def add_txn(user, txn_type, category, amount, date, time, note,
                 from_account=None, to_account=None, from_name=None, to_name=None):
        nonlocal counter
        while True:
            txn_id = f"TXN2026{counter:05d}"
            counter += 1
            if not db.execute("SELECT 1 FROM transactions WHERE txn_id=?", (txn_id,)).fetchone():
                break
        db.execute("""
            INSERT INTO transactions
            (txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (txn_id, user["id"], txn_type, category, amount, user["balance"],
              from_account, to_account, from_name, to_name, note, "Success", date, time))

    salaries = [
        ("2026-01-01", 40000), ("2026-02-01", 40000), ("2026-03-01", 40000),
        ("2026-04-01", 42000), ("2026-05-01", 40000), ("2026-06-01", 40000),
        ("2026-07-01", 40000), ("2026-08-01", 40000), ("2026-09-01", 40000),
        ("2026-10-01", 40000), ("2026-11-01", 40000), ("2026-12-01", 60000),
    ]
    for date, amount in salaries:
        add_txn(rahul, "Deposit", "Salary",
                 amount, date, "09:00:00",
                 "Salary Credit" if amount == 40000 else ("Salary Credit + Bonus" if date == "2026-04-01" else "Salary + Year End Bonus"),
                 from_account="TRUSTVAULT-HR", to_account=rahul["account_number"],
                 from_name="Trust Vault Payroll", to_name=rahul["name"])

    expenses = [
        ("2026-01-10","UPI","Food",8500,"Swiggy"), ("2026-01-15","Transfer","Rent",12000,"House Owner"), ("2026-01-20","Recharge","Bills",2500,"Jio Recharge"),
        ("2026-02-08","UPI","Shopping",10200,"Amazon"), ("2026-02-14","Transfer","Rent",12000,"House Owner"), ("2026-02-18","Bill Pay","Bills",5800,"Electricity Bill"),
        ("2026-03-05","UPI","Food",9400,"Zomato"), ("2026-03-12","Transfer","Rent",12000,"House Owner"), ("2026-03-22","UPI","Travel",7500,"Ola Cab"),
        ("2026-04-06","UPI","Shopping",15000,"Flipkart"), ("2026-04-10","Transfer","Rent",12000,"House Owner"), ("2026-04-19","Bill Pay","Bills",6200,"Water Bill"),
        ("2026-05-09","UPI","Food",11000,"Swiggy"), ("2026-05-15","Transfer","Rent",12000,"House Owner"), ("2026-05-25","UPI","Travel",9900,"Train Ticket"),
        ("2026-06-07","UPI","Shopping",13500,"Myntra"), ("2026-06-12","Transfer","Rent",12000,"House Owner"), ("2026-06-28","Bill Pay","Bills",4800,"DTH Recharge"),
        ("2026-07-15","UPI","Food",12000,"Swiggy"), ("2026-08-10","UPI","Shopping",18500,"Amazon"),
        ("2026-09-05","Bill Pay","Bills",9800,"Electricity Bill"), ("2026-10-12","Transfer","Rent",22000,"House Owner"),
        ("2026-11-20","Bill Pay","Bills",15000,"Credit Card Bill"), ("2026-12-10","UPI","Other",51969,"Shopping + Bills"),
        ("2026-12-05","UPI","Food",8000,"Dinner"), ("2026-12-15","Transfer","Rent",12000,"House Owner"),
    ]
    for date, txn_type, category, amount, note in expenses:
        add_txn(rahul, txn_type, category, amount, date, "18:30:00", note,
                 from_account=rahul["account_number"], to_account="EXTERNAL",
                 from_name=rahul["name"], to_name=note)

    transfer_samples = [
        ("2026-03-10", rahul, priya, 5000),
        ("2026-06-15", amit, rahul, 10000),
        ("2026-09-18", rahul, sneha, 3000),
        ("2026-12-08", vikash, rahul, 7500),
    ]
    for date, sender, receiver, amount in transfer_samples:
        add_txn(sender, "Transfer", "Transfer", amount, date, "12:00:00",
                 f"Demo transfer to {receiver['name']}",
                 sender["account_number"], receiver["account_number"],
                 sender["name"], receiver["name"])
        add_txn(receiver, "Transfer", "Transfer", amount, date, "12:00:00",
                 f"Received from {sender['name']}",
                 sender["account_number"], receiver["account_number"],
                 sender["name"], receiver["name"])

    db.execute("INSERT INTO meta(key,value) VALUES('sample_v2','true')")
    db.commit()
    db.close()


init_db()
seed_database()


def migrate_bank_brand():
    db = sqlite3.connect(DB_PATH)
    db.execute("UPDATE users SET upi_id=REPLACE(upi_id, '@meridian', '@trustvault')")
    db.execute("UPDATE users SET ifsc=REPLACE(ifsc, 'MERI', 'TVLT') WHERE ifsc LIKE 'MERI%'")
    db.execute("UPDATE transactions SET from_account=REPLACE(from_account, 'MERIDIAN', 'TRUSTVAULT')")
    db.execute("UPDATE transactions SET to_account=REPLACE(to_account, 'MERIDIAN', 'TRUSTVAULT')")
    db.execute("UPDATE transactions SET from_name=REPLACE(from_name, 'Meridian Bank', 'Trust Vault')")
    db.execute("UPDATE transactions SET to_name=REPLACE(to_name, 'Meridian Bank', 'Trust Vault')")
    db.commit()
    db.close()


migrate_bank_brand()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            return render_template("signup.html", error="Email already registered")
        suffix = uuid.uuid4().hex[:7].upper()
        account_number = "".join(str((ord(c) + i) % 10) for i, c in enumerate(suffix))[:10].rjust(10, "0")
        if db.execute("SELECT id FROM users WHERE account_number=?", (account_number,)).fetchone():
            account_number = str(5020000000 + (db.execute("SELECT COUNT(*) FROM users").fetchone()[0]) + 100)
        upi_id = f"{email.split('@')[0]}@trustvault"
        if db.execute("SELECT id FROM users WHERE upi_id=?", (upi_id,)).fetchone():
            upi_id = f"{email.split('@')[0]}{uuid.uuid4().hex[:4]}@trustvault"
        card = "".join(str((ord(c) + i) % 10) for i, c in enumerate(suffix + "CARD"))[:16].rjust(16, "0")
        pin = "".join(str((ord(c) + i) % 10) for i, c in enumerate(suffix))[:4].rjust(4, "0")
        cur = db.execute("""
            INSERT INTO users(name,email,phone,password,account_number,upi_id,ifsc,balance,card_number,card_status,pin,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (name, email, phone, generate_password_hash(password), account_number, upi_id,
              "TVLT0001001", 0, card, "Active", pin, "Active", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        db.commit()
        session["user_id"] = cur.lastrowid
        return redirect(url_for("dashboard"))
    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not user or not check_password_hash(user["password"], password):
            return render_template("login.html", error="Invalid email or password")
        if user["status"] in ("Blocked", "Frozen"):
            return render_template("login.html", error="Account is blocked or frozen")
        session["user_id"] = user["id"]
        session["is_admin"] = False
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if email == "admin@bank.com" and password == "admin123":
            session.clear()
            session["is_admin"] = True
            return redirect(url_for("admin_dashboard"))
        return render_template("login.html", admin=True, error="Invalid admin credentials")
    return render_template("login.html", admin=True)


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    mini = db.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT 5", (user["id"],)).fetchall()
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")
    today_spend = db.execute("""
        SELECT COALESCE(SUM(amount),0) FROM transactions
        WHERE user_id=? AND date=? AND type!='Deposit'
    """, (user["id"], today)).fetchone()[0]
    month_income = db.execute("""
        SELECT COALESCE(SUM(amount),0) FROM transactions
        WHERE user_id=? AND date LIKE ? AND type='Deposit'
    """, (user["id"], f"{month}%")).fetchone()[0]
    month_expense = db.execute("""
        SELECT COALESCE(SUM(amount),0) FROM transactions
        WHERE user_id=? AND date LIKE ? AND type!='Deposit'
    """, (user["id"], f"{month}%")).fetchone()[0]
    transaction_count = db.execute("SELECT COUNT(*) FROM transactions WHERE user_id=?", (user["id"],)).fetchone()[0]
    return render_template("dashboard.html", user=user, mini=mini, today_spend=today_spend,
                           month_income=month_income, month_expense=month_expense,
                           transaction_count=transaction_count)


def perform_credit(db, user_id, amount, txn_type, category, note, date=None, time=None,
                   from_account=None, to_account=None, from_name=None, to_name=None):
    user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        raise ValueError("Account not found")
    new_balance = float(user["balance"]) + float(amount)
    db.execute("UPDATE users SET balance=? WHERE id=?", (new_balance, user_id))
    txn_id = next_txn_id(db)
    date = date or datetime.now().strftime("%Y-%m-%d")
    time = time or datetime.now().strftime("%H:%M:%S")
    db.execute("""
        INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (txn_id, user_id, txn_type, category, amount, new_balance, from_account, to_account,
          from_name, to_name, note, "Success", date, time))
    return db.execute("SELECT * FROM transactions WHERE txn_id=?", (txn_id,)).fetchone(), new_balance


@app.route("/deposit", methods=["GET", "POST"])
@login_required
def deposit():
    user = get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    result = None
    if request.method == "POST":
        try:
            amount = float(request.form.get("amount", 0))
            if amount <= 0:
                raise ValueError("Amount must be greater than zero")
            db = get_db()
            db.execute("BEGIN IMMEDIATE")
            txn, balance = perform_credit(db, user["id"], amount, "Deposit", "Income",
                                          request.form.get("note", "") or request.form.get("method", "Cash"),
                                          from_account=request.form.get("method", "Cash"),
                                          to_account=user["account_number"], from_name=request.form.get("method", "Cash"),
                                          to_name=user["name"])
            db.commit()
            payload = dict(txn)
            socketio.emit("balance_update", {"user_id": user["id"], "balance": balance, "account_number": user["account_number"]},
                          room=f"user-{user['id']}")
            socketio.emit("new_transaction", payload)
            socketio.emit("admin_update", {})
            result = payload
        except Exception as exc:
            get_db().rollback()
            return render_template("deposit.html", user=user, error=str(exc))
    return render_template("deposit.html", user=user, result=result)


@app.route("/withdraw", methods=["GET", "POST"])
@login_required
def withdraw():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    result = None
    error = None
    if request.method == "POST":
        try:
            amount = float(request.form.get("amount", 0))
            pin = request.form.get("pin", "")
            if pin != user["pin"]:
                raise ValueError("Invalid PIN")
            if amount <= 0:
                raise ValueError("Amount must be greater than zero")
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
            if amount > float(user["balance"]):
                raise ValueError("Insufficient Balance")
            new_balance = float(user["balance"]) - amount
            db.execute("UPDATE users SET balance=? WHERE id=?", (new_balance, user["id"]))
            txn_id = next_txn_id(db)
            now = datetime.now()
            db.execute("""
                INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (txn_id, user["id"], "Withdraw", "Withdrawal", amount, new_balance,
                  user["account_number"], request.form.get("method", "ATM"), user["name"], "Cash",
                  request.form.get("note", "Cash withdrawal"), "Success",
                  now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")))
            txn = db.execute("SELECT * FROM transactions WHERE txn_id=?", (txn_id,)).fetchone()
            db.commit()
            payload = dict(txn)
            socketio.emit("balance_update", {"user_id": user["id"], "balance": new_balance, "account_number": user["account_number"]},
                          room=f"user-{user['id']}")
            socketio.emit("new_transaction", payload)
            socketio.emit("admin_update", {})
            result = payload
        except Exception as exc:
            db.rollback()
            error = str(exc)
    return render_template("withdraw.html", user=user, result=result, error=error)


@app.route("/transfer", methods=["GET", "POST"])
@login_required
def transfer():
    db = get_db()
    sender = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    demos = db.execute("SELECT * FROM users WHERE account_number LIKE '5020001%' AND id!=?", (sender["id"],)).fetchall()
    result = None
    error = None
    if request.method == "POST":
        try:
            amount = float(request.form.get("amount", 0))
            destination = request.form.get("destination", "").strip()
            if amount <= 0:
                raise ValueError("Amount must be greater than zero")
            db.execute("BEGIN IMMEDIATE")
            sender = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
            receiver = db.execute("""
                SELECT * FROM users WHERE account_number=? OR upi_id=?
            """, (destination, destination)).fetchone()
            if not receiver or receiver["status"] in ("Blocked", "Frozen"):
                raise ValueError("Destination account not found, frozen, or blocked")
            if receiver["id"] == sender["id"]:
                raise ValueError("Cannot transfer money to the same account")
            if amount > float(sender["balance"]):
                raise ValueError("Insufficient Balance")

            sender_balance = float(sender["balance"]) - amount
            receiver_balance = float(receiver["balance"]) + amount
            db.execute("UPDATE users SET balance=? WHERE id=?", (sender_balance, sender["id"]))
            db.execute("UPDATE users SET balance=? WHERE id=?", (receiver_balance, receiver["id"]))
            now = datetime.now()
            debit_id = next_txn_id(db)
            db.execute("""
                INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (debit_id, sender["id"], "Transfer", request.form.get("category", "Transfer"), amount,
                  sender_balance, sender["account_number"], receiver["account_number"], sender["name"], receiver["name"],
                  request.form.get("note", "Money transfer"), "Success", now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")))
            debit = db.execute("SELECT * FROM transactions WHERE txn_id=?", (debit_id,)).fetchone()
            credit_id = next_txn_id(db)
            db.execute("""
                INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (credit_id, receiver["id"], "Transfer", "Received", amount, receiver_balance,
                  sender["account_number"], receiver["account_number"], sender["name"], receiver["name"],
                  f"Received from {sender['name']}", "Success", now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")))
            credit = db.execute("SELECT * FROM transactions WHERE txn_id=?", (credit_id,)).fetchone()
            db.commit()
            socketio.emit("balance_update", {"user_id": sender["id"], "balance": sender_balance, "account_number": sender["account_number"]},
                          room=f"user-{sender['id']}")
            socketio.emit("balance_update", {"user_id": receiver["id"], "balance": receiver_balance, "account_number": receiver["account_number"]},
                          room=f"user-{receiver['id']}")
            socketio.emit("new_transaction", dict(debit))
            socketio.emit("new_transaction", dict(credit))
            socketio.emit("transfer_toast", {"receiver_id": receiver["id"], "amount": amount, "sender": sender["name"]},
                          room=f"user-{receiver['id']}")
            socketio.emit("admin_update", {})
            result = {"debit": dict(debit), "credit": dict(credit), "receiver": receiver["name"]}
        except Exception as exc:
            db.rollback()
            error = str(exc)
    return render_template("transfer.html", user=sender, demos=demos, result=result, error=error)


@app.route("/upi-pay", methods=["GET", "POST"])
@login_required
def upi_pay():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if request.method == "POST":
        try:
            amount = float(request.form.get("amount", 0))
            destination = request.form.get("upi_id", "").strip()
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
            receiver = db.execute("SELECT * FROM users WHERE upi_id=?", (destination,)).fetchone()
            if not receiver or receiver["status"] in ("Blocked", "Frozen"):
                raise ValueError("Destination account not found, frozen, or blocked")
            if amount <= 0 or amount > float(user["balance"]):
                raise ValueError("Invalid amount or Insufficient Balance")
            sender_balance = float(user["balance"]) - amount
            receiver_balance = float(receiver["balance"]) + amount
            db.execute("UPDATE users SET balance=? WHERE id=?", (sender_balance, user["id"]))
            db.execute("UPDATE users SET balance=? WHERE id=?", (receiver_balance, receiver["id"]))
            now = datetime.now()
            debit_id = next_txn_id(db)
            db.execute("""
                INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (debit_id, user["id"], "UPI", request.form.get("category", "Other"), amount,
                  sender_balance, user["account_number"], receiver["account_number"], user["name"], receiver["name"],
                  request.form.get("note", ""), "Success", now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")))
            credit_id = next_txn_id(db)
            db.execute("""
                INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (credit_id, receiver["id"], "UPI", "Received", amount, receiver_balance,
                  user["account_number"], receiver["account_number"], user["name"], receiver["name"],
                  f"UPI received from {user['name']}", "Success", now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")))
            db.commit()
            txn = db.execute("SELECT * FROM transactions WHERE txn_id=?", (debit_id,)).fetchone()
            socketio.emit("balance_update", {"user_id": user["id"], "balance": sender_balance}, room=f"user-{user['id']}")
            socketio.emit("balance_update", {"user_id": receiver["id"], "balance": receiver_balance}, room=f"user-{receiver['id']}")
            socketio.emit("new_transaction", dict(txn))
            socketio.emit("admin_update", {})
            return render_template("bills.html", user=user, page_title="UPI Payment", success=dict(txn))
        except Exception as exc:
            db.rollback()
            return render_template("bills.html", user=user, page_title="UPI Payment", error=str(exc))
    return render_template("bills.html", user=user, page_title="UPI Payment")


@app.route("/bills", methods=["GET", "POST"])
@login_required
def bills():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if request.method == "POST":
        try:
            amount = float(request.form.get("amount", 0))
            action = request.form.get("action", "Bill Pay")
            category = "Bills"
            if action == "Recharge":
                txn_type = "Recharge"
                note = f"{request.form.get('operator')} recharge - {request.form.get('phone')}"
            else:
                txn_type = "Bill Pay"
                note = f"{request.form.get('biller')} - {request.form.get('consumer')}"
            if amount <= 0:
                raise ValueError("Amount must be greater than zero")
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
            if amount > float(user["balance"]):
                raise ValueError("Insufficient Balance")
            new_balance = float(user["balance"]) - amount
            db.execute("UPDATE users SET balance=? WHERE id=?", (new_balance, user["id"]))
            txn_id = next_txn_id(db)
            now = datetime.now()
            db.execute("""
                INSERT INTO transactions(txn_id,user_id,type,category,amount,balance_after,from_account,to_account,from_name,to_name,note,status,date,time)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (txn_id, user["id"], txn_type, category, amount, new_balance,
                  user["account_number"], "TRUSTVAULT-BILLER", user["name"], "Service Provider",
                  note, "Success", now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")))
            txn = db.execute("SELECT * FROM transactions WHERE txn_id=?", (txn_id,)).fetchone()
            db.commit()
            socketio.emit("balance_update", {"user_id": user["id"], "balance": new_balance}, room=f"user-{user['id']}")
            socketio.emit("new_transaction", dict(txn))
            socketio.emit("admin_update", {})
            return render_template("bills.html", user=user, page_title="Bills & Recharge", success=dict(txn))
        except Exception as exc:
            db.rollback()
            return render_template("bills.html", user=user, page_title="Bills & Recharge", error=str(exc))
    return render_template("bills.html", user=user, page_title="Bills & Recharge")


@app.route("/transactions")
@login_required
def transactions():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    query = "SELECT * FROM transactions WHERE user_id=?"
    params = [user["id"]]
    txn_type = request.args.get("type", "")
    year = request.args.get("year", "")
    search = request.args.get("search", "").strip()
    date = request.args.get("date", "")
    if txn_type:
        query += " AND type=?"
        params.append(txn_type)
    if year:
        query += " AND date LIKE ?"
        params.append(f"{year}%")
    if date:
        query += " AND date=?"
        params.append(date)
    if search:
        query += " AND (txn_id LIKE ? OR note LIKE ? OR from_name LIKE ? OR to_name LIKE ?)"
        term = f"%{search}%"
        params.extend([term, term, term, term])
    query += " ORDER BY date DESC, time DESC, id DESC"
    rows = db.execute(query, params).fetchall()
    return render_template("transactions.html", user=user, transactions=rows,
                           filters={"type": txn_type, "year": year, "search": search, "date": date})


@app.route("/mini-statement")
@login_required
def mini_statement():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    rows = db.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC,time DESC,id DESC LIMIT 5",
                      (user["id"],)).fetchall()
    return render_template("mini_statement.html", user=user, transactions=rows)


@app.route("/statement.pdf")
@login_required
def statement_pdf():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    rows = db.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC,time DESC,id DESC",
                      (user["id"],)).fetchall()
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    pdf.setTitle("Bank Statement")
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(40, height-50, "Trust Vault - Account Statement")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(40, height-70, f"{user['name']} | Account: {user['account_number']} | Balance: Rs. {user['balance']:,.2f}")
    y = height - 100
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(40, y, "Date")
    pdf.drawString(100, y, "TXN ID")
    pdf.drawString(180, y, "Type")
    pdf.drawString(260, y, "Amount")
    pdf.drawString(330, y, "Balance")
    pdf.drawString(400, y, "Status")
    y -= 18
    pdf.setFont("Helvetica", 8)
    for row in rows:
        if y < 50:
            pdf.showPage()
            y = height - 50
        pdf.drawString(40, y, row["date"])
        pdf.drawString(100, y, row["txn_id"][:18])
        pdf.drawString(180, y, row["type"])
        pdf.drawRightString(315, y, f"{row['amount']:,.2f}")
        pdf.drawRightString(390, y, f"{row['balance_after']:,.2f}")
        pdf.drawString(400, y, row["status"])
        y -= 14
    pdf.save()
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"statement_{user['account_number']}.pdf", mimetype="application/pdf")


@app.route("/cards", methods=["GET", "POST"])
@login_required
def cards():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    message = None
    if request.method == "POST":
        action = request.form.get("action")
        if action == "toggle":
            status = "Blocked" if user["card_status"] == "Active" else "Active"
            db.execute("UPDATE users SET card_status=? WHERE id=?", (status, user["id"]))
            message = f"Card {status.lower()} successfully"
        elif action == "pin":
            if check_password_hash(user["password"], request.form.get("password", "")):
                new_pin = request.form.get("pin", "")
                if len(new_pin) == 4 and new_pin.isdigit():
                    db.execute("UPDATE users SET pin=? WHERE id=?", (new_pin, user["id"]))
                    message = "PIN changed successfully"
                else:
                    message = "PIN must be exactly 4 digits"
            else:
                message = "Incorrect login password"
        db.commit()
        user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    return render_template("cards.html", user=user, message=message)


@app.route("/customers")
@login_required
def customers():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    search = request.args.get("search", "").strip()
    query = "SELECT u.*, (SELECT COUNT(*) FROM transactions t WHERE t.user_id=u.id) transaction_count FROM users u"
    params = []
    if search:
        query += " WHERE u.name LIKE ? OR u.account_number LIKE ? OR u.upi_id LIKE ? OR u.phone LIKE ?"
        term = f"%{search}%"
        params = [term, term, term, term]
    query += " ORDER BY u.id"
    rows = db.execute(query, params).fetchall()
    return render_template("customers.html", user=user, customers=rows, search=search)


@app.route("/customers/<int:customer_id>")
@login_required
def customer_profile(customer_id):
    db = get_db()
    viewer = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    customer = db.execute("SELECT * FROM users WHERE id=?", (customer_id,)).fetchone()
    if not customer:
        return "Customer not found", 404
    rows = db.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC,time DESC,id DESC",
                      (customer_id,)).fetchall()
    return render_template("customer_profile.html", user=viewer, customer=customer, transactions=rows)


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    today = datetime.now().strftime("%Y-%m-%d")
    customers = db.execute("SELECT * FROM users ORDER BY id").fetchall()
    total_balance = db.execute("SELECT COALESCE(SUM(balance),0) FROM users").fetchone()[0]
    today_count = db.execute("SELECT COUNT(*) FROM transactions WHERE date=?", (today,)).fetchone()[0]
    deposits = db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE date=? AND type='Deposit'", (today,)).fetchone()[0]
    withdrawals = db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE date=? AND type='Withdraw'", (today,)).fetchone()[0]
    transfers = db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE date=? AND type='Transfer'", (today,)).fetchone()[0]
    year_income = db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE date LIKE '2026-%' AND type='Deposit'").fetchone()[0]
    year_expense = db.execute("""
        SELECT COALESCE(SUM(amount),0) FROM transactions
        WHERE date LIKE '2026-%' AND type!='Deposit'
    """).fetchone()[0]
    live = db.execute("SELECT t.*,u.name FROM transactions t JOIN users u ON u.id=t.user_id ORDER BY t.id DESC LIMIT 30").fetchall()
    return render_template("admin.html", customers=customers, total_balance=total_balance,
                           today_count=today_count, deposits=deposits, withdrawals=withdrawals,
                           transfers=transfers, year_income=year_income, year_expense=year_expense, live=live)


@app.route("/admin/customers")
@admin_required
def admin_customers():
    db = get_db()
    search = request.args.get("search", "").strip()
    query = "SELECT u.*, (SELECT COUNT(*) FROM transactions t WHERE t.user_id=u.id) transaction_count FROM users u"
    params = []
    if search:
        query += " WHERE u.name LIKE ? OR u.account_number LIKE ? OR u.upi_id LIKE ? OR u.phone LIKE ?"
        term = f"%{search}%"
        params = [term, term, term, term]
    query += " ORDER BY u.id"
    rows = db.execute(query, params).fetchall()
    return render_template("admin_customers.html", customers=rows, search=search)


@app.route("/admin/customer/<int:customer_id>")
@admin_required
def admin_customer(customer_id):
    db = get_db()
    customer = db.execute("SELECT * FROM users WHERE id=?", (customer_id,)).fetchone()
    if not customer:
        return "Customer not found", 404
    rows = db.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC,time DESC,id DESC",
                      (customer_id,)).fetchall()
    return render_template("customer_profile.html", user=customer, customer=customer, transactions=rows, admin=True)


@app.route("/admin/action", methods=["POST"])
@admin_required
def admin_action():
    db = get_db()
    customer_id = int(request.form.get("customer_id"))
    action = request.form.get("action")
    customer = db.execute("SELECT * FROM users WHERE id=?", (customer_id,)).fetchone()
    if not customer:
        return redirect(url_for("admin_customers"))
    if action == "block":
        db.execute("UPDATE users SET status='Blocked' WHERE id=?", (customer_id,))
    elif action == "unblock":
        db.execute("UPDATE users SET status='Active' WHERE id=?", (customer_id,))
    elif action == "freeze":
        db.execute("UPDATE users SET status='Frozen' WHERE id=?", (customer_id,))
    elif action == "deposit":
        try:
            amount = float(request.form.get("amount", 0))
            if amount <= 0:
                raise ValueError
            db.execute("BEGIN IMMEDIATE")
            txn, balance = perform_credit(db, customer_id, amount, "Deposit", "Admin Deposit",
                                          "Admin deposit", from_account="TRUSTVAULT-BANK",
                                          to_account=customer["account_number"], from_name="Trust Vault",
                                          to_name=customer["name"])
            db.commit()
            socketio.emit("balance_update", {"user_id": customer_id, "balance": balance}, room=f"user-{customer_id}")
            socketio.emit("new_transaction", dict(txn))
            socketio.emit("admin_update", {})
        except Exception:
            db.rollback()
    elif action == "pin":
        pin = request.form.get("pin", "")
        if len(pin) == 4 and pin.isdigit():
            db.execute("UPDATE users SET pin=? WHERE id=?", (pin, customer_id))
    db.commit()
    return redirect(request.referrer or url_for("admin_customers"))


@app.route("/api/dashboard-data")
@login_required
def dashboard_data():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    rows = db.execute("""
        SELECT * FROM transactions
        WHERE user_id=? AND date LIKE '2026-%'
        ORDER BY date ASC
    """, (user["id"],)).fetchall()
    monthly_expense = [0] * 12
    monthly_income = [0] * 12
    category_totals = {"Food": 0, "Shopping": 0, "Bills": 0, "Travel": 0, "Rent": 0, "Other": 0}
    expense_types = ("Withdraw", "Transfer", "UPI", "Bill Pay", "Recharge")
    for row in rows:
        month = int(row["date"][5:7]) - 1
        if row["type"] == "Deposit":
            monthly_income[month] += float(row["amount"])
        elif row["type"] in expense_types:
            monthly_expense[month] += float(row["amount"])
            category = row["category"] if row["category"] in category_totals else "Other"
            category_totals[category] += float(row["amount"])
    return jsonify({
        "balance": float(user["balance"]),
        "monthly_expense": monthly_expense,
        "monthly_income": monthly_income,
        "category_totals": category_totals,
    })


@app.route("/api/admin/search")
@admin_required
def admin_search_api():
    db = get_db()
    q = request.args.get("q", "").strip()
    customers = db.execute("""
        SELECT id,name,account_number,upi_id,balance,status FROM users
        WHERE name LIKE ? OR account_number LIKE ? OR upi_id LIKE ? OR phone LIKE ?
    """, tuple(f"%{q}%" for _ in range(4))).fetchall()
    txns = db.execute("""
        SELECT txn_id,type,amount,status,date FROM transactions
        WHERE txn_id LIKE ? OR from_name LIKE ? OR to_name LIKE ?
        ORDER BY id DESC LIMIT 20
    """, (f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()
    return jsonify({"customers": [dict(x) for x in customers], "transactions": [dict(x) for x in txns]})


@socketio.on("connect")
def socket_connect():
    if "user_id" in session:
        join_room(f"user-{session['user_id']}")


@socketio.on("join_admin")
@socketio.on("disconnect")
def socket_join_admin(_unused=None):
    pass


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=5000, debug=True)
