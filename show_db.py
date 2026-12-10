"""
Print what is in the database.

    python show_db.py                 # everything, from the local SQLite file
    python show_db.py users           # just one table
    python show_db.py rides requests

To look at the deployed database instead, point it at Render's External
Database URL, exactly as with seed.py:

    DATABASE_URL="postgresql://..." python show_db.py users

Read-only: it never writes anything. Phone numbers are shown because this
runs on your own machine against your own database, which is the same
access a database administrator already has.
"""

import sys

from app import app
from models import Feedback, Ride, SeatRequest, User, db


def table(headings, rows):
    """Print rows in aligned columns, sized to whatever is in them."""
    if not rows:
        print("  (nothing here yet)")
        return

    cells = [[("" if v is None else str(v)) for v in row] for row in rows]
    widths = [
        max(len(headings[i]), max(len(r[i]) for r in cells))
        for i in range(len(headings))
    ]

    print("  " + "  ".join(h.upper().ljust(widths[i]) for i, h in enumerate(headings)))
    print("  " + "  ".join("-" * w for w in widths))
    for row in cells:
        print("  " + "  ".join(row[i].ljust(widths[i]) for i in range(len(row))))
    print(f"\n  {len(rows)} row{'' if len(rows) == 1 else 's'}")


def show_users():
    print("\n=== USERS ===")
    people = db.session.query(User).order_by(User.id).all()
    table(
        ["id", "email", "name", "major", "year", "phone", "points", "rating"],
        [
            (
                p.id, p.email, p.full_name, p.major, p.year, p.phone, p.points,
                f"{p.rating} ({p.rating_count})" if p.rating else "-",
            )
            for p in people
        ],
    )


def show_rides():
    print("\n=== RIDES ===")
    rides = db.session.query(Ride).order_by(Ride.depart_at).all()
    table(
        ["id", "driver", "from", "to", "departs", "seats", "state", "map"],
        [
            (
                r.id, r.driver.full_name, r.from_place, r.to_place,
                r.depart_at.strftime("%Y-%m-%d %H:%M"),
                f"{r.seats_left}/{r.seats_total}", r.state,
                "yes" if r.has_map else "-",
            )
            for r in rides
        ],
    )


def show_requests():
    print("\n=== SEAT REQUESTS ===")
    asks = db.session.query(SeatRequest).order_by(SeatRequest.id).all()
    table(
        ["id", "ride", "passenger", "status", "message"],
        [
            (
                a.id, a.ride_id, a.passenger.full_name, a.status,
                (a.message[:34] + "…") if len(a.message) > 35 else a.message,
            )
            for a in asks
        ],
    )


def show_feedback():
    print("\n=== FEEDBACK ===")
    notes = db.session.query(Feedback).order_by(Feedback.id).all()
    table(
        ["id", "ride", "from", "about", "stars", "comment"],
        [
            (
                f.id, f.ride_id, f.author.full_name, f.about.full_name,
                "*" * f.rating, f.comment,
            )
            for f in notes
        ],
    )


TABLES = {
    "users": show_users,
    "rides": show_rides,
    "requests": show_requests,
    "feedback": show_feedback,
}


def main():
    wanted = [a.lower() for a in sys.argv[1:]] or list(TABLES)

    unknown = [w for w in wanted if w not in TABLES]
    if unknown:
        sys.exit(f"Don't know the table {unknown[0]!r}. "
                 f"Try: {', '.join(TABLES)}")

    with app.app_context():
        print(f"\nDatabase: {app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1]}")
        for name in wanted:
            TABLES[name]()
        print()


if __name__ == "__main__":
    main()
