"""
Fill the board with believable data, so the site can be shown rather than
described.

    python seed.py            # the local SQLite file
    DATABASE_URL="postgresql://…" python seed.py     # the live database

It creates eight students, a week of rides to both campuses with their
routes pinned on the map, a mix of pending, accepted and rejected requests,
and some feedback on rides that have already run. Everything is dated
relative to today, so the board is never stale.

Run it twice and it does nothing the second time, because every student is
looked up by email first. To start over, use --wipe.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

from app import app, from_local
from models import Feedback, Ride, SeatRequest, User, db

PASSWORD = "carpool123"  # every seeded account shares it, for demonstrating

STUDENTS = [
    # email, name, major, year, phone, car model, colour, bio
    ("maya.khoury@net.usek.edu.lb", "Maya Khoury", "Architecture", "3",
     "+96171234501", "Kia Picanto", "White", "Quiet rider, always on time."),
    ("rami.saad@net.usek.edu.lb", "Rami Saad", "Computer Science", "1",
     "+96171234502", "", "", "First year, usually coming up from Jounieh."),
    ("nour.aziz@net.usek.edu.lb", "Nour Aziz", "Business", "2",
     "+96171234503", "Hyundai Accent", "Grey", "Happy to wait five minutes."),
    ("elie.gerges@net.usek.edu.lb", "Elie Gerges", "Civil Engineering", "4",
     "+96171234504", "Toyota Yaris", "Blue", "Early starts, no smoking please."),
    ("lara.haddad@net.usek.edu.lb", "Lara Haddad", "Psychology", "2",
     "+96171234505", "", "", "I live right by the Zouk highway bridge."),
    ("karim.daou@net.usek.edu.lb", "Karim Daou", "Medicine", "5",
     "+96171234506", "Nissan Sunny", "Silver", "Zahlé run twice a week."),
    ("joy.chidiac@net.usek.edu.lb", "Joy Chidiac", "Graphic Design", "3",
     "+96171234507", "", "", "Music on, conversation optional."),
    ("tony.rizk@net.usek.edu.lb", "Tony Rizk", "Law", "4",
     "+96171234508", "Renault Clio", "Black", "Reliable, back by six."),
]

KASLIK = (33.9775, 35.6164)
ZAHLE = (33.8463, 35.9020)

# from, to, pins, when (days from today, hour, minute), seats, note
RIDES = [
    ("Jounieh", "USEK Kaslik", (33.9808, 35.6178), KASLIK, (0, 7, 40), 3,
     "I can wait five minutes at the bridge."),
    ("Zouk Mosbeh", "USEK Kaslik", (33.9697, 35.6142), KASLIK, (0, 8, 15), 2, ""),
    ("USEK Kaslik", "Jbeil", KASLIK, (34.1232, 35.6519), (0, 17, 30), 3,
     "Heading north after class."),
    ("Ballouneh", "USEK Kaslik", (33.9617, 35.6781), KASLIK, (1, 7, 15), 2,
     "No smoking, please."),
    ("Chtaura", "USEK Zahlé", (33.8203, 35.8558), ZAHLE, (1, 7, 50), 3,
     "Over the mountain road, weather permitting."),
    ("Adonis", "USEK Kaslik", (33.9830, 35.6360), KASLIK, (1, 16, 45), 2, ""),
    ("Ksara", "USEK Zahlé", (33.8181, 35.8906), ZAHLE, (2, 8, 0), 2, ""),
    ("USEK Kaslik", "Dbayeh", KASLIK, (33.9464, 35.5906), (2, 18, 0), 3,
     "Dropping along the highway."),
    # Two that have already run, so there is a history and some feedback.
    ("Jounieh", "USEK Kaslik", (33.9808, 35.6178), KASLIK, (-3, 7, 40), 3, ""),
    ("Zahlé", "USEK Zahlé", (33.8469, 35.9019), ZAHLE, (-6, 7, 30), 2, ""),
]

# ride index -> [(passenger index, status, message)]
REQUESTS = {
    0: [(1, "accepted", "I'll be at the Jounieh highway bridge."),
        (4, "pending", "Could you pass by Zouk on the way?"),
        (6, "pending", "")],
    1: [(6, "accepted", ""), (1, "rejected", "")],
    3: [(4, "pending", "I can walk down to the main road.")],
    4: [(1, "accepted", "Travelling light, just a laptop bag.")],
    6: [(2, "pending", "")],
    8: [(1, "accepted", ""), (2, "accepted", "")],
    9: [(4, "accepted", "")],
}

# ride index -> [(author index, about index, rating, comment)]
FEEDBACK = {
    8: [(1, 0, 5, "On time and an easy ride."),
        (0, 1, 5, "No trouble at all."),
        (0, 2, 4, "")],
    9: [(4, 5, 5, "Picked me up right where he said.")],
}


def local(days, hour, minute):
    """A time in Beirut, given as an offset in days from today."""
    day = datetime.now().date() + timedelta(days=days)
    return from_local(datetime(day.year, day.month, day.day, hour, minute))


def wipe():
    for model in (Feedback, SeatRequest, Ride, User):
        db.session.query(model).delete()
    db.session.commit()
    print("cleared every table")


def seed():
    people = []
    for email, name, major, year, phone, car, colour, bio in STUDENTS:
        person = db.session.query(User).filter_by(email=email).first()
        if person is None:
            person = User(email=email, full_name=name, major=major, year=year,
                          phone=phone, car_model=car, car_color=colour, bio=bio)
            person.set_password(PASSWORD)
            db.session.add(person)
        people.append(person)
    db.session.commit()
    print(f"{len(people)} students")

    rides = []
    for i, (where_from, where_to, pin_a, pin_b, when, seats, note) in enumerate(RIDES):
        driver = people[[0, 3, 0, 7, 5, 3, 5, 7, 0, 5][i]]
        depart = local(*when)

        ride = (
            db.session.query(Ride)
            .filter_by(driver_id=driver.id, from_place=where_from, depart_at=depart)
            .first()
        )
        if ride is None:
            ride = Ride(
                driver_id=driver.id, from_place=where_from, to_place=where_to,
                depart_at=depart, seats_total=seats, note=note,
                from_lat=pin_a[0], from_lng=pin_a[1],
                to_lat=pin_b[0], to_lng=pin_b[1],
            )
            db.session.add(ride)
        rides.append(ride)
    db.session.commit()
    print(f"{len(rides)} rides")

    made = 0
    for ride_index, asks in REQUESTS.items():
        for person_index, status, message in asks:
            ride, passenger = rides[ride_index], people[person_index]
            if passenger.id == ride.driver_id:
                continue
            existing = (
                db.session.query(SeatRequest)
                .filter_by(ride_id=ride.id, passenger_id=passenger.id)
                .first()
            )
            if existing:
                continue
            db.session.add(SeatRequest(
                ride_id=ride.id, passenger_id=passenger.id,
                message=message, status=status,
            ))
            made += 1
    db.session.commit()
    print(f"{made} seat requests")

    notes = 0
    for ride_index, reviews in FEEDBACK.items():
        for author_index, about_index, rating, comment in reviews:
            ride = rides[ride_index]
            author, about = people[author_index], people[about_index]
            existing = (
                db.session.query(Feedback)
                .filter_by(ride_id=ride.id, author_id=author.id, about_id=about.id)
                .first()
            )
            if existing:
                continue
            db.session.add(Feedback(
                ride_id=ride.id, author_id=author.id, about_id=about.id,
                rating=rating, comment=comment,
            ))
            notes += 1
    db.session.commit()
    print(f"{notes} pieces of feedback")


if __name__ == "__main__":
    with app.app_context():
        if "--wipe" in sys.argv:
            wipe()
        seed()
        print()
        print("Every seeded account uses the password:", PASSWORD)
        print("Sign in as maya.khoury@net.usek.edu.lb to see a driver with")
        print("requests waiting, or rami.saad@net.usek.edu.lb for a passenger.")
