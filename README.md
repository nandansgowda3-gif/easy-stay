# Easy Stay

A hotel booking web app. Python (Flask) backend with a SQLite database, and a single-page frontend served by the same app.

## Features

- Sign up, log in and log out (passwords are hashed, sessions use a signed cookie)
- Search hotels by city, by hotel name, or both. Includes 8 major Indian cities plus Lisbon, Kyoto and New York
- Choose guests and rooms (up to 3 guests per room)
- Pay by card, UPI or pay at hotel (demo payment, see below)
- Itemized bill with tax for every booking, saved under My bookings
- Prices and taxes are calculated on the server, never trusted from the browser

## Run it on your computer

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000 and log in with `demo@easystay.com` / `demo123`, or create an account.

Run the tests:

```bash
python -m unittest -v test_app
```

## Project layout

| File | Purpose |
| --- | --- |
| `app.py` | Flask app: database, API routes, validation |
| `hotels_seed.py` | Sample hotels. Edit this file to add cities or hotels (delete `easystay.db` to reload) |
| `static/index.html` | The frontend (HTML, CSS and JavaScript) |
| `test_app.py` | API tests |
| `Procfile`, `requirements.txt` | Deployment files |

## API

| Method and path | What it does |
| --- | --- |
| `POST /api/signup` | Create an account. Body: `name`, `email`, `password` |
| `POST /api/login` | Log in. Body: `email`, `password` |
| `POST /api/logout` | Log out |
| `GET /api/me` | Current user, or `null` |
| `GET /api/cities` | Cities with their currency |
| `GET /api/hotels` | Search. Query: `city`, `name`, `max_price`, `sort` (`rec`, `pl`, `ph`, `r`) |
| `POST /api/bookings` | Book (login required). Body: `hotel_id`, `check_in`, `check_out`, `guests`, `rooms`, `payment` |
| `GET /api/bookings` | Your bookings, each with its bill |
| `DELETE /api/bookings/<ref>` | Cancel one of your bookings |

`payment` is `{"method": "card", "card_number", "expiry": "MM/YY", "cvv"}`, `{"method": "upi", "upi_id"}` or `{"method": "hotel"}`.

## Deploy (Render, Railway or similar)

1. Push this folder to GitHub.
2. Create a new Web Service from the repo.
3. Build command: `pip install -r requirements.txt`. Start command: `gunicorn app:app`.
4. Set environment variables: `SECRET_KEY` (a long random string) and `COOKIE_SECURE=1`.
5. SQLite is a file, and many hosts wipe it on every deploy. For permanent data, attach a persistent disk and set `DATABASE` to a path on it, or move to PostgreSQL.

## Deploy to Vercel

1. Push this folder to a GitHub repository and import it in Vercel.
2. In the Vercel project settings, add `SECRET_KEY` with a long random value and set `COOKIE_SECURE=1` for Production, Preview, and Development as needed. Generate a value with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. Deploy. The `api/index.py` function serves both the Flask API and the frontend.

Vercel's `/tmp` database is temporary and may be isolated between function instances. This deployment is suitable only as a demo; accounts and bookings are not durable. Use a managed persistent database before relying on bookings.

## Before using this for real customers

- **Payments are a demo.** The server checks card, UPI and expiry formats, stores only the last 4 digits of a card, and charges nothing. For real payments, add a provider such as Razorpay or Stripe in `create_booking` in `app.py`, and let their hosted checkout collect the card details.
- **Hotels are sample data.** For real worldwide inventory, connect a hotel API such as Amadeus and replace the `hotels` queries in `app.py`.
- Add rate limiting on login and email confirmations (for example Flask-Limiter and Flask-Mail).
