"""Local SQLite storage. No external database or credentials required."""
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from time import time

DB = Path(__file__).with_name("demo.sqlite3")


def iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def connect():
    conn = sqlite3.connect(DB, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@asynccontextmanager
async def lifespan(app):
    db = connect()
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id TEXT PRIMARY KEY, name TEXT, email TEXT UNIQUE, password BLOB,
          phone TEXT, termsAcceptedAt TEXT, termsVersion TEXT);
        CREATE TABLE IF NOT EXISTS sessions(
          digest BLOB PRIMARY KEY, uid TEXT REFERENCES users, expires REAL);
        CREATE TABLE IF NOT EXISTS events(
          id TEXT PRIMARY KEY, title TEXT, category TEXT, city TEXT, venueName TEXT,
          starts REAL, bannerUrl TEXT, price INTEGER, capacity INTEGER);
        CREATE TABLE IF NOT EXISTS orders(
          id TEXT PRIMARY KEY, uid TEXT REFERENCES users, total INTEGER, created REAL);
        CREATE TABLE IF NOT EXISTS holds(
          id TEXT PRIMARY KEY, uid TEXT REFERENCES users, event TEXT REFERENCES events,
          quantity INTEGER CHECK(quantity>0), expires REAL, booking TEXT REFERENCES orders);
        CREATE TABLE IF NOT EXISTS tickets(
          id TEXT PRIMARY KEY, booking TEXT REFERENCES orders, event TEXT REFERENCES events);
        CREATE TABLE IF NOT EXISTS leads(id TEXT PRIMARY KEY, details TEXT);
        """)
        seeds = [
            ("chill-tuesday", "Chill Tuesday", "chill", "Delhi", "Hauz Khas Social", 499),
            ("makers-monday", "Makers Monday", "workshop", "Gurugram", "Cyber Hub", 799),
            ("saturday-kitchen", "Saturday Kitchen", "food", "Mumbai", "Bandra Studio", 999),
            ("sunday-sketch", "Sunday Sketch", "art", "Bengaluru", "Indiranagar", 399),
        ]
        india = timezone(timedelta(hours=5, minutes=30))
        now = datetime.now(india)
        for weekday, (key, title, category, city, venue, price) in zip((1, 0, 5, 6), seeds):
            days = (weekday - now.weekday()) % 7 or 7
            start = (now + timedelta(days=days)).replace(hour=19, minute=0, second=0, microsecond=0)
            # Each week's session has independent inventory and historical tickets.
            db.execute("DELETE FROM events WHERE starts < ? AND id NOT IN (SELECT event FROM holds)", (time(),))
            if db.execute("SELECT 1 FROM events WHERE title=? AND starts>?", (title,time())).fetchone():
                continue
            poster = key
            if db.execute("SELECT 1 FROM events WHERE id=?", (key,)).fetchone():
                key += "-" + start.date().isoformat()
            db.execute("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?,?)",
                       (key, title, category, city, venue, start.timestamp(),
                        f"/images/events/{poster}.svg", price*100, 50))
        db.commit()
    finally:
        db.close()
    yield


def transaction():
    db = connect()
    try:
        with db:
            # Lock before checking stock so concurrent requests cannot oversell.
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def catalog(db):
    rows = db.execute("""
        SELECT e.*, e.capacity - COALESCE(sum(h.quantity),0) remaining
        FROM events e LEFT JOIN holds h ON e.id=h.event
        AND (h.booking IS NOT NULL OR h.expires>?)
        GROUP BY e.id ORDER BY e.starts
    """, (time(),))
    for row in rows:
        event = dict(row)
        event["eventDate"] = iso(event.pop("starts"))
        remaining = event.pop("remaining")
        event["ticketTypes"] = [dict(id=event["id"]+"-ga", name="General Admission",
            priceInPaise=event.pop("price"), totalQuantity=event.pop("capacity"),
            remaining=remaining, gstPercent=0, gstInclusive=True)]
        event.update(listingType="EVENT", status="PUBLISHED", featured=True,
                     bookingStatus="OPEN" if remaining else "SOLD_OUT",
                     description=f"{event['title']} at {event['venueName']}. Local demo event.",
                     galleryUrls=[], organizer={"businessName": "Showcase"})
        yield event
