"""MapYourVibe showcase API. Only use fictional accounts and data."""
from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import hashlib
import secrets
import sqlite3
from time import time
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .store import catalog, iso, lifespan, transaction

app = FastAPI(title="MapYourVibe • Local demo", lifespan=lifespan)
DB = Depends(transaction)


@app.exception_handler(HTTPException)
async def failure(request, exc):
    return JSONResponse({"success": False, "message": exc.detail}, exc.status_code)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"success": False, "message": "Check the submitted fields."}, 422)


def ok(data=None):
    return {"success": True, "message": "Success", "data": data}


def key():
    return secrets.token_hex(16)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def password_hash(value, salt):
    return salt + hashlib.scrypt(value.encode(), salt=salt, n=16384, r=8, p=1)


def signed_in(request: Request, db=DB):
    row = db.execute("""
        SELECT id,name,email,phone,termsAcceptedAt,termsVersion FROM users
        JOIN sessions ON users.id=sessions.uid WHERE digest=? AND expires>?
    """, (digest(request.cookies.get("demo_session", "")), time())).fetchone()
    if not row:
        raise HTTPException(401, "Please sign in.")
    # The showcase skips email delivery and treats local accounts as verified.
    return dict(row, role="USER", emailVerified=True)


USER = Depends(signed_in)


class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=128)


class Signup(Login):
    name: str = Field(min_length=1, max_length=80)


def start_session(db, response, uid):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=?", (time(),))
    db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), uid, time()+86400))
    response.set_cookie("demo_session", token, httponly=True, samesite="lax", max_age=86400)
    row = db.execute("SELECT id,name,email,phone,termsAcceptedAt,termsVersion FROM users WHERE id=?",
                     (uid,)).fetchone()
    return ok({"user": dict(row, role="USER", emailVerified=True)})


@app.post("/api/auth/signup", status_code=201)
def signup(body: Signup, response: Response, db=DB):
    uid = key()
    try:
        db.execute("INSERT INTO users(id,name,email,password) VALUES(?,?,?,?)",
                   (uid, body.name, body.email.lower(), password_hash(body.password, secrets.token_bytes(16))))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email already registered.")
    return start_session(db, response, uid)


@app.post("/api/auth/login")
def login(body: Login, response: Response, db=DB):
    row = db.execute("SELECT id,password FROM users WHERE email=?", (body.email.lower(),)).fetchone()
    if not row or not secrets.compare_digest(row["password"], password_hash(body.password, row["password"][:16])):
        raise HTTPException(401, "Invalid login.")
    return start_session(db, response, row["id"])


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db=DB):
    db.execute("DELETE FROM sessions WHERE digest=?", (digest(request.cookies.get("demo_session", "")),))
    response.delete_cookie("demo_session")
    return ok()


@app.get("/api/auth/me")
@app.get("/api/users/profile")
def profile(user=USER):
    return ok(user)


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str | None = Field(None, max_length=20)


@app.patch("/api/users/profile")
def edit(body: Profile, db=DB, user=USER):
    db.execute("UPDATE users SET name=?,phone=? WHERE id=?", (body.name, body.phone, user["id"]))
    return ok(user | body.model_dump())


class Consent(BaseModel):
    agree: Literal[True]
    version: str = Field(max_length=60)


@app.post("/api/users/consent")
def consent(body: Consent, db=DB, user=USER):
    stamp = iso(time())
    db.execute("UPDATE users SET termsAcceptedAt=?,termsVersion=? WHERE id=?", (stamp, body.version, user["id"]))
    return ok(dict(termsAcceptedAt=stamp, termsVersion=body.version))


@app.get("/api/events")
@app.get("/api/search")
def events(city: str = "", category: str = "", search: str = "", q: str = "", type: str = "", db=DB):
    aliases = {"gurgaon": "gurugram", "bangalore": "bengaluru", "bombay": "mumbai"}
    location = aliases.get(city.lower(), city.lower())
    return ok([e for e in catalog(db)
               if location in ("", "all india", e["city"].lower())
               and category.lower() in ("", e["category"].lower())
               and type.upper() in ("", "EVENT")
               and (search or q).lower() in e["description"].lower()
               and e["eventDate"] > iso(time())])


@app.get("/api/analytics/trending")
def trending(limit: int = 10, db=DB):
    items = events(db=db)["data"]
    return ok(sorted(items, key=lambda e: e["ticketTypes"][0]["remaining"])[:max(0, limit)])


@app.get("/api/events/{event_id}")
def detail(event_id: str, db=DB):
    for event in catalog(db):
        if event["id"] == event_id:
            return ok(event)
    raise HTTPException(404, "Event not found.")


class Reservation(BaseModel):
    entityType: Literal["TICKET_TYPE"]
    entityId: str
    quantity: int = Field(strict=True, ge=1, le=10)


@app.post("/api/inventory/reserve")
def reserve(body: Reservation, db=DB, user=USER):
    event = detail(body.entityId.removesuffix("-ga"), db)["data"]
    tier = event["ticketTypes"][0]
    if tier["id"] != body.entityId or event["eventDate"] <= iso(time()) or tier["remaining"] < body.quantity:
        raise HTTPException(409, "Tickets unavailable.")
    rid, expires = key(), time()+600
    db.execute("INSERT INTO holds VALUES(?,?,?,?,?,NULL)", (rid, user["id"], event["id"], body.quantity, expires))
    return ok(dict(id=rid, status="HELD", expiresAt=iso(expires)))


@app.post("/api/inventory/{rid}/release")
def release(rid: str, db=DB, user=USER):
    db.execute("DELETE FROM holds WHERE id=? AND uid=? AND booking IS NULL", (rid, user["id"]))
    return ok()


class Order(BaseModel):
    reservationIds: list[str] = Field(min_length=1, max_length=10)


@app.post("/api/orders", status_code=201)
def checkout(body: Order, db=DB, user=USER):
    """Confirm a demo order atomically. No money changes hands."""
    ids = body.reservationIds
    marks = ",".join("?" for _ in ids)
    now = time()
    rows = db.execute(f"""
        SELECT h.*,e.price FROM holds h JOIN events e ON h.event=e.id
        WHERE h.id IN ({marks}) AND h.uid=? AND h.booking IS NULL AND h.expires>? AND e.starts>?
    """, (*ids, user["id"], now, now)).fetchall()
    if len(rows) != len(ids) or len({r["event"] for r in rows}) != 1:
        raise HTTPException(409, "Invalid, expired or already used reservation.")
    subtotal = sum(r["quantity"]*r["price"] for r in rows)
    fee = (subtotal*6+50)//100
    total = subtotal + fee + (fee*18+50)//100
    oid = key()
    db.execute("INSERT INTO orders VALUES(?,?,?,?)", (oid, user["id"], total, now))
    items = []
    for row in rows:
        db.execute("UPDATE holds SET booking=? WHERE id=?", (oid, row["id"]))
        items.append(dict(id=row["id"], ticketName="General Admission", quantity=row["quantity"]))
        for _ in range(row["quantity"]):
            db.execute("INSERT INTO tickets VALUES(?,?,?)", (key(), oid, row["event"]))
    return ok(dict(id=oid, totalAmountInPaise=total, items=items, demo=True))


@app.get("/api/orders")
@app.get("/api/users/bookings")
def bookings(db=DB, user=USER):
    rows = db.execute("SELECT * FROM orders WHERE uid=? ORDER BY created DESC", (user["id"],))
    return ok([dict(id=r["id"], totalInPaise=r["total"], createdAt=iso(r["created"]),
                    status="CONFIRMED", demo=True) for r in rows])


@app.get("/api/users/tickets")
@app.get("/api/tickets/my")
def tickets(db=DB, user=USER):
    listings = {e["id"]: e for e in catalog(db)}
    rows = db.execute("""SELECT t.*,o.created FROM tickets t JOIN orders o ON t.booking=o.id
                         WHERE o.uid=? ORDER BY created DESC""", (user["id"],))
    return ok([dict(id=r["id"], orderId=r["booking"], ticketNumber="DEMO-"+r["id"][:12],
                    createdAt=iso(r["created"]), status="ACTIVE", entriesAllowed=1,
                    orderItem=dict(ticketType=dict(name="General Admission", listing=listings[r["event"]])))
               for r in rows])


@app.get("/api/users/statistics")
def stats(db=DB, user=USER):
    orders = bookings(db, user)["data"]
    return ok(dict(totalBookings=len(orders), totalSpent=sum(o["totalInPaise"] for o in orders)/100,
                   activeTickets=len(tickets(db, user)["data"])))


class Lead(Profile):
    email: str = Field(max_length=254)
    organization: str | None = None
    city: str | None = None
    description: str | None = Field(None, max_length=3000)
    expectedAudience: int | None = None


@app.post("/api/leads", status_code=201)
def lead(body: Lead, db=DB):
    data = dict(id=key(), createdAt=iso(time()), status="NEW", **body.model_dump())
    db.execute("INSERT INTO leads VALUES(?,?)", (data["id"], body.model_dump_json()))
    return ok(data)


@app.get("/api/health")
def health():
    return ok({"mode": "local-showcase"})

ROOT = Path(__file__).resolve().parent
app.mount("/images/events", StaticFiles(directory=ROOT.parent / "public/images/events"), name="posters")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "index.html")
