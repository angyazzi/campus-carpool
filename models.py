"""
Database models for the Campus Carpool Board.

Three tables:

    users     — one row per student (there is no separate "driver" account)
    rides     — one row per posted ride
    requests  — one row per student asking for a seat on one ride

The interesting rules of the project live here as small properties:
how many seats are left, whether a ride is full, and what state it is in.
"""

from datetime import datetime, timezone

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utcnow():
    """Current time in UTC, stored without a timezone attached.

    Everything in the database is UTC. It is turned into Beirut time only
    when a page is drawn, so the site behaves the same whether it runs on
    your laptop or on Render's servers (which run in UTC).
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Students
# ---------------------------------------------------------------------------


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    # Profile. Empty until the student fills in the form after signing up.
    full_name = db.Column(db.String(60), default="", nullable=False)
    major = db.Column(db.String(50), default="", nullable=False)
    year = db.Column(db.String(2), default="", nullable=False)
    bio = db.Column(db.String(200), default="", nullable=False)
    car_model = db.Column(db.String(40), default="", nullable=False)
    car_color = db.Column(db.String(20), default="", nullable=False)

    # Never shown to another student unless they are on the same accepted
    # ride. See can_see_phone() in app.py — that check is the only way this
    # column ever reaches a page.
    phone = db.Column(db.String(25), default="", nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    rides = db.relationship(
        "Ride", back_populates="driver", cascade="all, delete-orphan"
    )
    seat_requests = db.relationship(
        "SeatRequest", back_populates="passenger", cascade="all, delete-orphan"
    )

    # -- passwords ----------------------------------------------------------

    def set_password(self, raw_password):
        """Stores a salted hash. The password itself is never saved.

        PBKDF2 is named explicitly rather than left to the default, so the
        same hashes work on every machine — some Python builds (including
        the one Apple ships) have no scrypt, which is Werkzeug's default.
        """
        self.password_hash = generate_password_hash(
            raw_password, method="pbkdf2:sha256"
        )

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    # -- small helpers used by the templates --------------------------------

    @property
    def profile_complete(self):
        return bool(self.full_name and self.major and self.year and self.phone)

    @property
    def first_name(self):
        return (self.full_name or "Student").split()[0]

    @property
    def initials(self):
        parts = (self.full_name or "?").split()[:2]
        return "".join(part[0] for part in parts).upper()

    @property
    def studies(self):
        """'Computer Engineering, Year 2'"""
        bits = [self.major, f"Year {self.year}" if self.year else ""]
        return ", ".join(b for b in bits if b)

    @property
    def car(self):
        return " ".join(b for b in [self.car_color, self.car_model] if b)

    def __repr__(self):
        return f"<User {self.email}>"


# ---------------------------------------------------------------------------
# Rides
# ---------------------------------------------------------------------------


class Ride(db.Model):
    __tablename__ = "rides"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    from_place = db.Column(db.String(60), nullable=False)
    to_place = db.Column(db.String(60), nullable=False)
    depart_at = db.Column(db.DateTime, nullable=False, index=True)  # UTC
    seats_total = db.Column(db.Integer, nullable=False)
    note = db.Column(db.String(200), default="", nullable=False)

    # Only 'open' and 'cancelled' are stored. "Full" and "completed" are
    # worked out below from the seats and the clock, so nothing has to run
    # in the background to keep rides up to date.
    status = db.Column(db.String(20), default="open", nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    driver = db.relationship("User", back_populates="rides")
    requests = db.relationship(
        "SeatRequest",
        back_populates="ride",
        cascade="all, delete-orphan",
        order_by="SeatRequest.created_at",
    )

    # -- seats --------------------------------------------------------------

    @property
    def seats_taken(self):
        """One seat per accepted request. Counted, never stored, so the
        number can't drift out of step with the requests themselves."""
        return sum(1 for r in self.requests if r.status == "accepted")

    @property
    def seats_left(self):
        return max(0, self.seats_total - self.seats_taken)

    @property
    def is_full(self):
        return self.seats_left == 0

    @property
    def has_departed(self):
        return self.depart_at < utcnow()

    @property
    def state(self):
        """open / full / cancelled / completed — what the badge shows."""
        if self.status == "cancelled":
            return "cancelled"
        if self.has_departed:
            return "completed"
        if self.is_full:
            return "full"
        return "open"

    @property
    def accepts_requests(self):
        """Can a student still ask for a seat right now?"""
        return self.state == "open"

    def pending_requests(self):
        return [r for r in self.requests if r.status == "pending"]

    def accepted_requests(self):
        return [r for r in self.requests if r.status == "accepted"]

    def closed_requests(self):
        return [r for r in self.requests if r.status in ("rejected", "cancelled")]

    def request_from(self, user):
        """The request this student sent for this ride, if any."""
        if user is None:
            return None
        for r in self.requests:
            if r.passenger_id == user.id:
                return r
        return None

    def __repr__(self):
        return f"<Ride {self.from_place} -> {self.to_place} at {self.depart_at}>"


# ---------------------------------------------------------------------------
# Seat requests
# ---------------------------------------------------------------------------


class SeatRequest(db.Model):
    """One student asking for one seat on one ride.

    Named SeatRequest rather than Request so it can't be confused with
    Flask's own `request` object.
    """

    __tablename__ = "requests"
    __table_args__ = (
        # A student can only ever have one request per ride. The database
        # itself refuses a second one.
        db.UniqueConstraint("ride_id", "passenger_id", name="one_request_per_ride"),
    )

    id = db.Column(db.Integer, primary_key=True)
    ride_id = db.Column(db.Integer, db.ForeignKey("rides.id"), nullable=False)
    passenger_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    message = db.Column(db.String(200), default="", nullable=False)

    # pending -> accepted / rejected / cancelled
    status = db.Column(db.String(20), default="pending", nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    decided_at = db.Column(db.DateTime)

    ride = db.relationship("Ride", back_populates="requests")
    passenger = db.relationship("User", back_populates="seat_requests")

    def __repr__(self):
        return f"<SeatRequest ride={self.ride_id} passenger={self.passenger_id} {self.status}>"
