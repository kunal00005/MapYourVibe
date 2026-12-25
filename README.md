# MapYourVibe | Event discovery and ticket booking

[Visit MapYourVibe](https://mapyourvibe.com) · [Run the Python demo](#run-locally) · [Explore the API](#how-booking-works)

MapYourVibe is a live platform where organizers can list events and sell tickets, and people can discover things to do in their city. This repository is a standalone Python version of the customer booking flow. You can try it with sample events without creating an account on the live site or spending any money.

The interesting part of a ticket sale is what happens when two people want the last seat. In this demo, starting checkout puts a temporary hold on the seat. If the buyer leaves, the hold expires after ten minutes and the seat becomes available again. If they confirm, the app saves the order and issues a ticket they can find the next time they sign in.

## Try a booking

Search for **Delhi**, select **Chill Tuesday**, and book a demo ticket. Watch the available count drop by one, then sign out and back in. The same ticket number should still appear under **My demo tickets**.

## Inside the project

| Component | What it does |
| --- | --- |
| Python and FastAPI | Handle accounts, event search, reservations and checkout |
| Pydantic | Validate request fields and ticket quantities |
| SQLite | Store sessions, inventory, orders and tickets in a local database |
| HTML, CSS and JavaScript | Render event cards and the ticket wallet directly from FastAPI |

The live platform and this demo use separate data. The demo runs without production credentials, payment keys, Node.js or a hosted database.

## Run locally

Use Python 3.12. From the repository root, run these commands in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8401
```

On macOS or Linux, use python3 to create the environment and .venv/bin/python for the other commands.

Open [the demo](http://127.0.0.1:8401/) or [Swagger UI](http://127.0.0.1:8401/docs).

1. Search by city or title.
2. Select **Sign in** and create a local account with fictional details and a unique demo password.
3. Book a demo ticket. Check the remaining inventory and the ticket number under My demo tickets.
4. Sign out and back in to see the persisted booking.

## How booking works

The API creates a ten-minute reservation and checks remaining inventory inside a SQLite transaction. Checkout checks ownership and expiry, calculates the illustrative total in paise, and creates one ticket per seat. The demo confirms orders immediately. It never charges a card or sends email.

| Endpoint | Purpose |
| --- | --- |
| GET /api/events | Filter events by city, category or search |
| GET /api/events/{event_id} | Inspect an event and its inventory |
| POST /api/auth/signup | Create a local user and session |
| POST /api/inventory/reserve | Hold seats |
| POST /api/orders | Confirm reservations |
| GET /api/users/tickets | List the current user's tickets |

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest backend.test_demo -v
```

Tests use temporary databases. They cover account access, search, booking totals, availability, release, duplicate checkout, expiry and ownership checks.

## Scope

This is a portfolio demo for local use. Tickets have no real-world validity. Email verification is simulated. This edition omits live integrations, payment processing, organizer and admin dashboards, payouts, refunds, production account recovery and venue check-in. Keep the server bound to loopback. Use only fictional data. The database is created at backend/demo.sqlite3 and is ignored by Git.

