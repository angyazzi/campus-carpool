"""
Database models for the Campus Carpool Board.

Three tables:

    users     one row per student (there is no separate "driver" account)
    rides     one row per posted ride
    requests  one row per student asking for a seat on one ride
    feedback  one row per rating left after a ride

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
    # ride. See can_see_phone() in app.py, which is the only way this column
    # ever reaches a page.
    phone = db.Column(db.String(25), default="", nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    rides = db.relationship(
        "Ride", back_populates="driver", cascade="all, delete-orphan"
    )
    seat_requests = db.relationship(
        "SeatRequest", back_populates="passenger", cascade="all, delete-orphan"
    )
    ratings_received = db.relationship(
        "Feedback",
        foreign_keys="Feedback.about_id",
        back_populates="about",
        cascade="all, delete-orphan",
    )

    # -- points -------------------------------------------------------------
    #
    # Weighted toward driving, because the scheme exists to thank the people
    # who carry others, but a passenger who turns up earns something too.
    # Worked out from the rides themselves rather than stored in a column, so
    # a total can never drift away from what actually happened.

    POINTS_PER_RIDE = 10
    POINTS_PER_PASSENGER = 15
    POINTS_PER_SEAT_TAKEN = 4  # riding counts too, just for less

    @property
    def rides_driven(self):
        """Rides I posted that actually ran: departed and not called off."""
        return [r for r in self.rides if r.state == "completed"]

    @property
    def passengers_carried(self):
        return sum(len(r.accepted_requests()) for r in self.rides_driven)

    @property
    def rides_taken(self):
        """Rides I rode in as an accepted passenger, that actually ran."""
        return [
            r
            for r in self.seat_requests
            if r.status == "accepted" and r.ride and r.ride.state == "completed"
        ]

    @property
    def points(self):
        """Driving earns the most, because that is what the scheme is for,
        but turning up as a passenger counts as well."""
        return (
            len(self.rides_driven) * self.POINTS_PER_RIDE
            + self.passengers_carried * self.POINTS_PER_PASSENGER
            + len(self.rides_taken) * self.POINTS_PER_SEAT_TAKEN
        )

    @property
    def tier(self):
        """A name for the points total, so the number means something."""
        points = self.points
        if points >= 500:
            return "Gold driver"
        if points >= 250:
            return "Silver driver"
        if points >= 100:
            return "Bronze driver"
        if points > 0:
            return "On the road"
        return "New here"

    @property
    def rating(self):
        """Average score out of 5, or None if nobody has rated them yet."""
        scores = [f.rating for f in self.ratings_received]
        return round(sum(scores) / len(scores), 1) if scores else None

    @property
    def rating_count(self):
        return len(self.ratings_received)

    # -- passwords ----------------------------------------------------------

    def set_password(self, raw_password):
        """Stores a salted hash. The password itself is never saved.

        PBKDF2 is named explicitly rather than left to the default, so the
        same hashes work on every machine. Some Python builds (including the
        one Apple ships) have no scrypt, which is Werkzeug's default.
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

    # Where the two ends actually are, dropped on the map by the driver.
    # Nullable, because a ride typed without touching the map still works.
    from_lat = db.Column(db.Float)
    from_lng = db.Column(db.Float)
    to_lat = db.Column(db.Float)
    to_lng = db.Column(db.Float)

    # Live location. Off by default and only ever switched on by the driver
    # themselves; see share_location() in app.py.
    live_on = db.Column(db.Boolean, default=False, nullable=False)
    live_lat = db.Column(db.Float)
    live_lng = db.Column(db.Float)
    live_at = db.Column(db.DateTime)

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
    feedback = db.relationship(
        "Feedback", back_populates="ride", cascade="all, delete-orphan"
    )

    @property
    def has_map(self):
        return None not in (self.from_lat, self.from_lng, self.to_lat, self.to_lng)

    @property
    def live_age_seconds(self):
        """How stale the last live position is. None if never sent."""
        if not self.live_at:
            return None
        return int((utcnow() - self.live_at).total_seconds())

    @property
    def is_live(self):
        """Sharing on, a position sent, and that position less than two
        minutes old. A driver who closes the tab goes quiet on his own."""
        age = self.live_age_seconds
        return bool(self.live_on and age is not None and age < 120)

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
    def minutes_away(self):
        """Minutes until it leaves, or None once it has gone."""
        if self.has_departed:
            return None
        return int((self.depart_at - utcnow()).total_seconds() // 60)

    @property
    def leaving_soon(self):
        """Within the next two hours: worth shouting about on the board."""
        away = self.minutes_away
        return away is not None and away <= 120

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


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------


class Feedback(db.Model):
    """One student's word on another, after a ride they actually shared.

    Only written once the ride has departed and only between two people who
    were on it together, so it can't be used to rate a stranger.
    """

    __tablename__ = "feedback"
    __table_args__ = (
        # One review per person per ride — not one review per ride. A driver
        # who carried three passengers has three people to rate.
        db.UniqueConstraint(
            "ride_id", "author_id", "about_id", name="one_review_per_person"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    ride_id = db.Column(db.Integer, db.ForeignKey("rides.id"), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    about_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    rating = db.Column(db.Integer, nullable=False)  # 1 to 5
    comment = db.Column(db.String(200), default="", nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    ride = db.relationship("Ride", back_populates="feedback")
    author = db.relationship("User", foreign_keys=[author_id])
    about = db.relationship(
        "User", foreign_keys=[about_id], back_populates="ratings_received"
    )

    def __repr__(self):
        return f"<Feedback ride={self.ride_id} {self.rating}/5>"
