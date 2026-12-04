"""Easy Stay: hotel booking backend (Flask + SQLite)."""
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timezone

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from hotels_seed import HOTELS, INDIA

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE", os.path.join(BASE, "easystay.db"))
USD_PER_INR = 1 / 83  # only used to sort hotels of different currencies together

secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    if os.environ.get("VERCEL"):
        raise RuntimeError("Set SECRET_KEY in the Vercel project environment.")
    secret_key = "dev-only-change-me"

app = Flask(__name__, static_folder="static", static_url_path="")
app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
)
if secret_key == "dev-only-change-me":
    print("WARNING: SECRET_KEY is not set. Set it before deploying.")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hotels (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  city TEXT NOT NULL,
  currency TEXT NOT NULL,
  price INTEGER NOT NULL,
  rating REAL NOT NULL,
  stars INTEGER NOT NULL,
  amenities TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ref TEXT NOT NULL UNIQUE,
  user_id INTEGER NOT NULL REFERENCES users(id),
  hotel_id INTEGER NOT NULL REFERENCES hotels(id),
  check_in TEXT NOT NULL,
  check_out TEXT NOT NULL,
  nights INTEGER NOT NULL,
  rooms INTEGER NOT NULL,
  guests INTEGER NOT NULL,
  rate INTEGER NOT NULL,
  subtotal INTEGER NOT NULL,
  tax INTEGER NOT NULL,
  tax_label TEXT NOT NULL,
  total INTEGER NOT NULL,
  currency TEXT NOT NULL,
  pay_label TEXT NOT NULL,
  paid INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'confirmed',
  created_at TEXT NOT NULL
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM hotels").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO hotels (name, city, currency, price, rating, stars, amenities) VALUES (?,?,?,?,?,?,?)",
            [
                (n, c, "INR" if c in INDIA else "USD", p, r, s, ",".join(a))
                for n, c, p, r, s, a in HOTELS
            ],
        )
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        db.execute(
            "INSERT INTO users (name, email, password_hash, created_at) VALUES (?,?,?,?)",
            ("Demo Guest", "demo@easystay.com", generate_password_hash("demo123"), now()),
        )
    db.commit()
    db.close()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def fail(message, code=400):
    return jsonify({"error": message}), code


def body():
    return request.get_json(silent=True) or {}


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return get_db().execute("SELECT id, name, email FROM users WHERE id = ?", (uid,)).fetchone()


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------- auth ----------
@app.post("/api/signup")
def signup():
    d = body()
    name = str(d.get("name", "")).strip()
    email = str(d.get("email", "")).strip().lower()
    pw = str(d.get("password", ""))
    if not name:
        return fail("Enter your full name.")
    if not EMAIL_RE.match(email):
        return fail("Enter a valid email address.")
    if len(pw) < 6:
        return fail("Password must be at least 6 characters.")
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        return fail("An account with this email already exists. Log in instead.", 409)
    cur = db.execute(
        "INSERT INTO users (name, email, password_hash, created_at) VALUES (?,?,?,?)",
        (name, email, generate_password_hash(pw), now()),
    )
    db.commit()
    session.clear()
    session["uid"] = cur.lastrowid
    return jsonify({"user": {"name": name, "email": email}}), 201


@app.post("/api/login")
def login():
    d = body()
    email = str(d.get("email", "")).strip().lower()
    pw = str(d.get("password", ""))
    row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not row or not check_password_hash(row["password_hash"], pw):
        return fail("Email or password is wrong. Check both or create an account.", 401)
    session.clear()
    session["uid"] = row["id"]
    return jsonify({"user": {"name": row["name"], "email": row["email"]}})


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/me")
def me():
    u = current_user()
    return jsonify({"user": dict(u) if u else None})


# ---------- hotels ----------
def hotel_json(r):
    return {
        "id": r["id"], "name": r["name"], "city": r["city"], "currency": r["currency"],
        "price": r["price"], "rating": r["rating"], "stars": r["stars"],
        "amenities": r["amenities"].split(","),
    }


@app.get("/api/cities")
def cities():
    rows = get_db().execute(
        "SELECT city, currency, COUNT(*) AS n FROM hotels GROUP BY city, currency ORDER BY city"
    ).fetchall()
    return jsonify({"cities": [dict(r) for r in rows]})


@app.get("/api/hotels")
def hotels():
    city = request.args.get("city", "").strip()
    name = request.args.get("name", "").strip().lower()
    sort = request.args.get("sort", "rec")
    sql, args = "SELECT * FROM hotels WHERE 1=1", []
    if city and city != "All cities":
        sql += " AND city = ?"
        args.append(city)
        mp = request.args.get("max_price", type=float)
        if mp:
            sql += " AND price <= ?"
            args.append(mp)
    if name:
        esc = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " AND lower(name) LIKE ? ESCAPE '\\'"
        args.append(f"%{esc}%")
    usd = f"(CASE WHEN currency = 'INR' THEN price * {USD_PER_INR} ELSE price END)"
    order = {"pl": usd + " ASC", "ph": usd + " DESC", "r": "rating DESC"}.get(sort, "id ASC")
    rows = get_db().execute(sql + " ORDER BY " + order, args).fetchall()
    return jsonify({"hotels": [hotel_json(r) for r in rows]})


# ---------- bookings ----------
def booking_json(r):
    return {
        "ref": r["ref"], "guest_name": r["guest_name"], "hotel_name": r["hotel_name"], "city": r["city"],
        "check_in": r["check_in"], "check_out": r["check_out"], "nights": r["nights"],
        "rooms": r["rooms"], "guests": r["guests"], "rate": r["rate"], "subtotal": r["subtotal"],
        "tax": r["tax"], "tax_label": r["tax_label"], "total": r["total"], "currency": r["currency"],
        "payment": r["pay_label"], "paid": bool(r["paid"]), "status": r["status"],
        "date": r["created_at"][:10],
    }


BOOKING_SELECT = """
SELECT b.*, h.name AS hotel_name, h.city AS city, u.name AS guest_name
FROM bookings b JOIN hotels h ON h.id = b.hotel_id JOIN users u ON u.id = b.user_id
"""


def parse_day(s):
    try:
        return date.fromisoformat(str(s))
    except ValueError:
        return None


def check_payment(p):
    """Validate payment details. Returns (label, paid, error). Card numbers and CVV are never stored."""
    method = str(p.get("method", ""))
    if method == "hotel":
        return "Pay at hotel", False, None
    if method == "card":
        num = re.sub(r"\s", "", str(p.get("card_number", "")))
        m = re.fullmatch(r"(\d{2})/(\d{2})", str(p.get("expiry", "")).strip())
        if not re.fullmatch(r"\d{16}", num):
            return None, None, "Enter a 16-digit card number."
        if not m or not 1 <= int(m.group(1)) <= 12:
            return None, None, "Enter a valid expiry date in MM/YY format."
        y, mo = 2000 + int(m.group(2)), int(m.group(1))
        today = date.today()
        if (y, mo) < (today.year, today.month):
            return None, None, "This card has expired."
        if not re.fullmatch(r"\d{3,4}", str(p.get("cvv", ""))):
            return None, None, "Enter the 3 or 4 digit CVV."
        return "Card ending " + num[-4:], True, None
    if method == "upi":
        upi = str(p.get("upi_id", "")).strip()
        if not re.fullmatch(r"[\w.\-]{2,}@[\w.\-]{2,}", upi):
            return None, None, "Enter a valid UPI ID, like name@bank."
        return "UPI " + upi, True, None
    return None, None, "Choose a payment method."


@app.post("/api/bookings")
def create_booking():
    user = current_user()
    if not user:
        return fail("Log in to book a hotel.", 401)
    d = body()
    db = get_db()
    hotel = db.execute("SELECT * FROM hotels WHERE id = ?", (d.get("hotel_id"),)).fetchone()
    if not hotel:
        return fail("Hotel not found.", 404)
    cin, cout = parse_day(d.get("check_in")), parse_day(d.get("check_out"))
    if not cin or not cout:
        return fail("Enter check-in and check-out dates.")
    if cin < date.today():
        return fail("Check-in can't be in the past.")
    nights = (cout - cin).days
    if nights < 1:
        return fail("Check-out must be after check-in.")
    if nights > 30:
        return fail("You can book up to 30 nights at a time.")
    try:
        guests, rooms = int(d.get("guests")), int(d.get("rooms"))
    except (TypeError, ValueError):
        return fail("Enter the number of guests and rooms.")
    if not 1 <= guests <= 12:
        return fail("Guests must be between 1 and 12.")
    if not 1 <= rooms <= 6:
        return fail("Rooms must be between 1 and 6.")
    if rooms > guests:
        return fail("You can't book more rooms than guests.")
    if rooms * 3 < guests:
        return fail(f"Each room fits up to 3 guests. Book at least {-(-guests // 3)} rooms.")
    label, paid, err = check_payment(d.get("payment") or {})
    if err:
        return fail(err)

    # The server calculates every price. Never trust amounts from the browser.
    india = hotel["currency"] == "INR"
    subtotal = hotel["price"] * nights * rooms
    tax = round(subtotal * (0.12 if india else 0.10))
    ref = None
    for _ in range(10):
        cand = "ES" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        if not db.execute("SELECT 1 FROM bookings WHERE ref = ?", (cand,)).fetchone():
            ref = cand
            break
    if not ref:
        return fail("Could not create the booking. Try again.", 500)
    db.execute(
        """INSERT INTO bookings (ref, user_id, hotel_id, check_in, check_out, nights, rooms, guests, rate,
           subtotal, tax, tax_label, total, currency, pay_label, paid, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (ref, user["id"], hotel["id"], cin.isoformat(), cout.isoformat(), nights, rooms, guests,
         hotel["price"], subtotal, tax, "GST (12%)" if india else "Taxes (10%)", subtotal + tax,
         hotel["currency"], label, int(paid), now()),
    )
    db.commit()
    row = db.execute(BOOKING_SELECT + " WHERE b.ref = ?", (ref,)).fetchone()
    return jsonify({"booking": booking_json(row)}), 201


@app.get("/api/bookings")
def list_bookings():
    user = current_user()
    if not user:
        return fail("Log in to see your bookings.", 401)
    rows = get_db().execute(
        BOOKING_SELECT + " WHERE b.user_id = ? AND b.status = 'confirmed' ORDER BY b.id DESC", (user["id"],)
    ).fetchall()
    return jsonify({"bookings": [booking_json(r) for r in rows]})


@app.delete("/api/bookings/<ref>")
def cancel_booking(ref):
    user = current_user()
    if not user:
        return fail("Log in to cancel a booking.", 401)
    db = get_db()
    cur = db.execute(
        "UPDATE bookings SET status = 'cancelled' WHERE ref = ? AND user_id = ? AND status = 'confirmed'",
        (ref, user["id"]),
    )
    db.commit()
    if cur.rowcount == 0:
        return fail("Booking not found.", 404)
    return jsonify({"ok": True})


# ---------- frontend ----------
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


init_db()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=int(os.environ.get("PORT", 5000)))
