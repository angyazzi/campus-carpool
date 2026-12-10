"""
End-to-end test of the whole carpool flow.

Run it with:    python test_flow.py

It uses Flask's built-in test client and a throwaway SQLite database, so it
touches nothing real — your own data is left alone and no server has to be
running. It walks through the same steps a person would: three students sign
up, one posts a ride, the others ask for seats, the driver accepts and
rejects, somebody gives up a seat.

The checks worth knowing about are the privacy ones: a phone number must not
appear in a page before the request is accepted, and must disappear again if
the passenger cancels.
"""

import os, re, sys, tempfile

tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/test.db"
os.environ["SECRET_KEY"] = "test-key"
os.environ["ALLOWED_EMAIL_DOMAINS"] = ""  # the suite uses @uni.edu addresses
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app  # noqa: E402

app.config["TESTING"] = True

failures = []


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f"  -- {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(label)


def token(client, url="/login"):
    """The CSRF token for this client's session.

    It belongs to the session rather than to any one page, so if the page
    asked for has no form on it — a stranger gets 403, a rejected
    passenger sees no buttons — fall back to one that does. Otherwise the
    post would fail on a missing token and hide the 403 being tested.
    """
    for candidate in (url, "/profile", "/login"):
        html = client.get(candidate).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', html)
        if m:
            return m.group(1)
    return ""


def make_student(email, name, major, year, phone, car=""):
    c = app.test_client()
    t = token(c, "/signup")
    r = c.post("/signup", data={"csrf_token": t, "email": email, "password": "secret123"},
               follow_redirects=True)
    assert r.status_code == 200, r.status_code
    t = token(c, "/profile/setup")
    c.post("/profile/setup", data={
        "csrf_token": t, "full_name": name, "major": major, "year": year,
        "phone": phone, "bio": "Test rider", "car_model": car, "car_color": "White" if car else "",
    }, follow_redirects=True)
    return c


print("=== accounts ===")
driver = make_student("driver@uni.edu", "Maya Khoury", "Architecture", "3", "+96171111111", "Kia Picanto")
rider = make_student("rider@uni.edu", "Rami Saad", "Computer Science", "1", "+96171222222")
outsider = make_student("other@uni.edu", "Nour Aziz", "Business", "2", "+96171333333")

board = driver.get("/board").get_data(as_text=True)
check("driver reaches the board after profile setup", "The board" in board)

print("\n=== posting a ride ===")
t = token(driver, "/post")
r = driver.post("/post", data={
    "csrf_token": t, "from_place": "Jounieh", "to_place": "USEK, Kaslik",
    "date": "2027-06-01", "time": "07:40", "seats": "2", "note": "No smoking",
}, follow_redirects=True)
html = r.get_data(as_text=True)
check("ride posted", "Jounieh" in html and "USEK, Kaslik" in html)
check("ride shows 2 of 2 seats left", "2 of 2 seats left" in html)

board = rider.get("/board").get_data(as_text=True)
check("ride appears on another student's board", "Jounieh" in board)
check("board shows driver first name only", "Maya" in board and "Maya Khoury" not in board)

print("\n=== privacy before acceptance ===")
prof = rider.get("/user/1").get_data(as_text=True)
check("driver phone hidden from stranger", "+96171111111" not in prof)
check("stranger sees the explanation instead", "once a seat request is accepted" in prof)

print("\n=== requesting a seat ===")
t = token(rider, "/ride/1")
r = rider.post("/ride/1/request", data={"csrf_token": t, "message": "At the bridge"},
               follow_redirects=True)
html = r.get_data(as_text=True)
check("request sent", "Request sent!" in html)
check("request shows as pending", "Waiting for the driver" in html)

html = rider.get("/ride/1").get_data(as_text=True)
check("passenger still cannot see driver phone while pending", "+96171111111" not in html)

html = driver.get("/ride/1").get_data(as_text=True)
check("driver sees the pending request", "Rami Saad" in html and "1 pending request" in html)
check("driver sees the message", "At the bridge" in html)
check("driver cannot see passenger phone while pending", "+96171222222" not in html)

t = token(rider, "/ride/1")
r = rider.post("/ride/1/request", data={"csrf_token": t, "message": "again"}, follow_redirects=True)
check("second request for same ride refused", "already asked" in r.get_data(as_text=True))

print("\n=== only the driver decides ===")
t = token(outsider, "/ride/1")
r = outsider.post("/request/1/accept", data={"csrf_token": t})
check("a stranger cannot accept a request", r.status_code == 403, f"got {r.status_code}")
t = token(rider, "/ride/1")
r = rider.post("/request/1/accept", data={"csrf_token": t})
check("the passenger cannot accept themselves", r.status_code == 403, f"got {r.status_code}")

r = rider.post("/request/1/accept", data={"csrf_token": "wrong-token"})
check("a form without a valid CSRF token is rejected", r.status_code == 400, f"got {r.status_code}")

print("\n=== accepting ===")
t = token(driver, "/ride/1")
r = driver.post("/request/1/accept", data={"csrf_token": t}, follow_redirects=True)
html = r.get_data(as_text=True)
check("driver sees confirmation", "Passenger accepted" in html)
check("seat count drops to 1 of 2", "1 of 2 seats left" in html)
check("driver now sees passenger phone", "+96171222222" in html)

html = rider.get("/ride/1").get_data(as_text=True)
check("passenger now sees driver phone", "+96171111111" in html)
check("passenger sees the car", "Kia Picanto" in html)

prof = rider.get("/user/1").get_data(as_text=True)
check("phone now shows on the driver's profile too", "+96171111111" in prof)

prof = outsider.get("/user/1").get_data(as_text=True)
check("an unrelated student still cannot see the phone", "+96171111111" not in prof)

print("\n=== filling up and reopening ===")
t = token(outsider, "/ride/1")
outsider.post("/ride/1/request", data={"csrf_token": t, "message": ""}, follow_redirects=True)
t = token(driver, "/ride/1")
driver.post("/request/2/accept", data={"csrf_token": t}, follow_redirects=True)
html = driver.get("/ride/1").get_data(as_text=True)
check("ride is now full", "badge-full" in html and "0 of 2 seats left" in html)

api = rider.get("/api/rides").get_json()
check("api reports the ride as full", api and api[0]["state"] == "full" and api[0]["seats_left"] == 0, str(api))

t = token(rider, "/ride/1")
r = rider.post("/request/1/cancel", data={"csrf_token": t}, follow_redirects=True)
check("passenger can give up their seat", "Request cancelled" in r.get_data(as_text=True))
html = driver.get("/ride/1").get_data(as_text=True)
check("seat is free again", "1 of 2 seats left" in html)
check("ride is no longer full", "badge-full" not in html)

html = rider.get("/ride/1").get_data(as_text=True)
check("passenger loses access to the phone after cancelling", "+96171111111" not in html)
check("passenger may ask again after cancelling", "Ask for a seat" in html)

print("\n=== rejecting ===")
t = token(rider, "/ride/1")
rider.post("/ride/1/request", data={"csrf_token": t, "message": "please"}, follow_redirects=True)
t = token(driver, "/ride/1")
driver.post("/request/1/reject", data={"csrf_token": t}, follow_redirects=True)
html = rider.get("/ride/1").get_data(as_text=True)
check("rejected passenger is told", "Not this time" in html)
check("rejected passenger cannot ask again", "Ask for a seat" not in html)

print("\n=== my rides ===")
html = driver.get("/my-rides?tab=driver").get_data(as_text=True)
check("driver tab lists the ride", "Jounieh" in html)
html = rider.get("/my-rides?tab=passenger").get_data(as_text=True)
check("passenger tab shows the rejected request", "badge-rejected" in html)

print("\n=== cancelling the ride ===")
t = token(driver, "/ride/1")
driver.post("/ride/1/cancel", data={"csrf_token": t}, follow_redirects=True)
board = rider.get("/board").get_data(as_text=True)
# Look for the card's link, not the word "Jounieh" — that also appears in
# the search box's placeholder text.
check("cancelled ride leaves the board", 'data-ride-card="1"' not in board)
check("empty board shows its empty state", "Be the first out" in board)

print("\n=== signing out ===")
check("the header no longer carries a log out button",
      "Log out" not in driver.get("/board").get_data(as_text=True))
prof = driver.get("/profile").get_data(as_text=True)
check("it lives on the profile instead", "Log out" in prof)
check("and asks for a second tap", 'data-confirm="Sign out?"' in prof)

print("\n=== phone numbers ===")
import app as _appmod
for written in ("03 123 456", "70-123-456", "+961 71 123 456", "0096176123456"):
    check(f"accepts {written!r}", _appmod.clean_phone(written) is not None)
check("every spelling is stored the same way",
      _appmod.clean_phone("03 123 456") == _appmod.clean_phone("+961 3 123 456")
      == "+9613123456")
for bad in ("01 234 567", "+1 555 123 4567", "7112345", "hello", ""):
    check(f"rejects {bad!r}", _appmod.clean_phone(bad) is None)

pc = app.test_client()
t = token(pc, "/signup")
pc.post("/signup", data={"csrf_token": t, "email": "phone@uni.edu",
        "password": "secret123"}, follow_redirects=True)
t = token(pc, "/profile/setup")
r = pc.post("/profile/setup", data={"csrf_token": t, "full_name": "P Test",
    "major": "CS", "year": "1", "phone": "0123", "bio": "", "car_model": "",
    "car_color": ""}, follow_redirects=True)
check("the form refuses a number that is not Lebanese",
      "Lebanese mobile number" in r.get_data(as_text=True))
t = token(pc, "/profile/setup")
r = pc.post("/profile/setup", data={"csrf_token": t, "full_name": "P Test",
    "major": "CS", "year": "1", "phone": "03 123 456", "bio": "",
    "car_model": "", "car_color": ""}, follow_redirects=True)
check("and accepts a real one", "The board" in r.get_data(as_text=True))

print("\n=== accents do not hide rides ===")
t = token(driver, "/post")
driver.post("/post", data={
    "csrf_token": t, "from_place": "Chtaura", "to_place": "USEK Zahle",
    "date": "2027-11-02", "time": "07:30", "seats": "2", "note": "",
}, follow_redirects=True)
# Typed without the accent, searched with it, and the other way round.
check("an accented search finds an unaccented ride",
      "Chtaura" in driver.get("/board?q=Zahl%C3%A9").get_data(as_text=True))
check("an unaccented search finds it too",
      "Chtaura" in driver.get("/board?q=Zahle").get_data(as_text=True))
check("the campus chip and the search agree",
      "USEK Zahlé · 1" in driver.get("/board").get_data(as_text=True))

print("\n=== the board ===")
# Its own two rides, because earlier tests cancel the ones above.
for hhmm in ("07:15", "17:45"):
    t = token(driver, "/post")
    driver.post("/post", data={
        "csrf_token": t, "from_place": "Ballouneh", "to_place": "USEK Kaslik",
        "date": "2027-10-04", "time": hhmm, "seats": "2", "note": "",
    }, follow_redirects=True)

board = driver.get("/board").get_data(as_text=True)
check("rides are grouped under a day heading", 'class="day-head"' in board)
check("the morning / evening toggle is there", 'class="segmented"' in board)
check("both rides are listed", "07:15" in board and "17:45" in board)

morning = driver.get("/board?when=morning").get_data(as_text=True)
check("morning keeps the 07:15 and drops the 17:45",
      "07:15" in morning and "17:45" not in morning)

evening = driver.get("/board?when=evening").get_data(as_text=True)
check("evening does the opposite",
      "17:45" in evening and "07:15" not in evening)
check("the chosen filter marks itself", 'class="is-on"' in evening)

print("\n=== map pins ===")
t = token(driver, "/post")
r = driver.post("/post", data={
    "csrf_token": t, "from_place": "Zouk Mosbeh", "to_place": "USEK Kaslik",
    "date": "2027-07-01", "time": "08:00", "seats": "2", "note": "",
    "from_lat": "33.9700", "from_lng": "35.6150",
    "to_lat": "33.9775", "to_lng": "35.6164",
}, follow_redirects=True)
html = r.get_data(as_text=True)
check("a pinned ride shows a map", 'id="ride-map"' in html)
check("the map carries both pins", 'data-from-lat="33.97"' in html and 'data-to-lat="33.9775"' in html)

t = token(driver, "/post")
r = driver.post("/post", data={
    "csrf_token": t, "from_place": "Jbeil", "to_place": "USEK Kaslik",
    "date": "2027-07-02", "time": "08:00", "seats": "1", "note": "",
    "from_lat": "33.97", "from_lng": "", "to_lat": "", "to_lng": "",
}, follow_redirects=True)
check("half a route is discarded, not half-drawn", 'id="ride-map"' not in r.get_data(as_text=True))

print("\n=== live location ===")
RIDE = 2  # the pinned ride
j = rider.get(f"/ride/{RIDE}/live.json").get_json()
check("not live until the driver switches it on", j == {"live": False}, str(j))

t = token(outsider, f"/ride/{RIDE}")
r = outsider.post(f"/ride/{RIDE}/live", data={"csrf_token": t, "on": "1"})
check("a stranger cannot switch on someone's location", r.status_code == 403, f"got {r.status_code}")

t = token(driver, f"/ride/{RIDE}")
driver.post(f"/ride/{RIDE}/live", data={"csrf_token": t, "on": "1"}, follow_redirects=True)
t = token(driver, f"/ride/{RIDE}")
r = driver.post(f"/ride/{RIDE}/ping", json={"lat": 33.972, "lng": 35.616},
                headers={"X-CSRF-Token": t})
check("the driver can report a position", r.get_json() == {"ok": True}, str(r.get_json()))

to = token(outsider, f"/ride/{RIDE}")
r = outsider.post(f"/ride/{RIDE}/ping", json={"lat": 1, "lng": 1},
                  headers={"X-CSRF-Token": to})
check("nobody else can report a position", r.status_code == 403, f"got {r.status_code}")

r = driver.post(f"/ride/{RIDE}/ping", json={"lat": 999, "lng": 0},
                headers={"X-CSRF-Token": t})
check("a nonsense position is refused", r.status_code == 400, f"got {r.status_code}")

j = rider.get(f"/ride/{RIDE}/live.json").get_json()
check("students can watch a live ride", j.get("live") and abs(j["lat"] - 33.972) < 0.001, str(j))

t = token(driver, f"/ride/{RIDE}")
driver.post(f"/ride/{RIDE}/live", data={"csrf_token": t, "on": "0"}, follow_redirects=True)
j = rider.get(f"/ride/{RIDE}/live.json").get_json()
check("switching off hides the position again", j == {"live": False}, str(j))

print("\n=== points live on profiles ===")
prof = rider.get("/user/1").get_data(as_text=True)
check("a profile shows the driving record", "Points" in prof)
check("the drivers page is gone", driver.get("/drivers").status_code == 404)

print("\n=== feedback ===")
t = token(rider, "/ride/1")
r = rider.post("/ride/1/feedback", data={"csrf_token": t, "about_id": 1, "rating": 5})
check("cannot review a ride you were rejected from", r.status_code == 403, f"got {r.status_code}")

print("\n=== feedback: one per person, not one per ride ===")
# A ride in the past with two accepted passengers, so the driver has two
# people to rate. This is the case the first version got wrong.
import datetime as _dt
from models import Ride as _Ride, SeatRequest as _SR, db as _db
with app.app_context():
    past = _Ride(driver_id=1, from_place="Zahle", to_place="USEK Zahle",
                 depart_at=_dt.datetime(2020, 5, 1, 7, 0), seats_total=3, note="")
    _db.session.add(past); _db.session.commit()
    pid = past.id
    for passenger in (2, 3):
        _db.session.add(_SR(ride_id=pid, passenger_id=passenger,
                            message="", status="accepted"))
    _db.session.commit()

html = driver.get(f"/ride/{pid}").get_data(as_text=True)
check("driver is offered feedback after the ride ran", "Leave feedback" in html)
check("driver sees both passengers to rate", "2 still to rate" in html)

t = token(driver, f"/ride/{pid}")
r = driver.post(f"/ride/{pid}/feedback",
                data={"csrf_token": t, "about_id": 2, "rating": 5, "comment": "On time"},
                follow_redirects=True)
check("first passenger rated", "feedback saved" in r.get_data(as_text=True))

t = token(driver, f"/ride/{pid}")
r = driver.post(f"/ride/{pid}/feedback",
                data={"csrf_token": t, "about_id": 3, "rating": 4, "comment": ""},
                follow_redirects=True)
check("second passenger rated too", "feedback saved" in r.get_data(as_text=True))

t = token(driver, f"/ride/{pid}")
r = driver.post(f"/ride/{pid}/feedback",
                data={"csrf_token": t, "about_id": 2, "rating": 1},
                follow_redirects=True)
check("but the same person cannot be rated twice",
      "already rated that person" in r.get_data(as_text=True))

t = token(driver, f"/ride/{pid}")
r = driver.post(f"/ride/{pid}/feedback",
                data={"csrf_token": t, "about_id": 99, "rating": 5})
check("cannot rate someone who was not on the ride", r.status_code == 403, f"got {r.status_code}")

print("\n=== ratings show on the profile ===")
prof = outsider.get("/user/2").get_data(as_text=True)
check("a rating appears on the rated student's profile", "from 1 ride" in prof, prof[:0])
prof = rider.get("/user/1").get_data(as_text=True)
check("the driver's record appears on their profile",
      "Points" in prof and "students carried" in prof.lower())

print("\n=== editing a ride ===")
t = token(driver, "/post")
r = driver.post("/post", data={
    "csrf_token": t, "from_place": "Adonis", "to_place": "USEK Kaslik",
    "date": "2027-09-01", "time": "09:00", "seats": "3", "note": "first note",
}, follow_redirects=True)
# Read the id off the page we landed on rather than guessing it.
EDIT = int(r.request.path.rsplit("/", 1)[-1])
html = driver.get(f"/ride/{EDIT}").get_data(as_text=True)
check("the driver sees an Edit button", f"/ride/{EDIT}/edit" in html)
check("nobody else does", f"/ride/{EDIT}/edit" not in rider.get(f"/ride/{EDIT}").get_data(as_text=True))

t = token(outsider, f"/ride/{EDIT}/edit")
r = outsider.post(f"/ride/{EDIT}/edit", data={"csrf_token": t, "from_place": "x",
    "to_place": "y", "date": "2027-09-01", "time": "09:00", "seats": "2", "note": ""})
check("a stranger cannot edit someone's ride", r.status_code == 403, f"got {r.status_code}")

t = token(driver, f"/ride/{EDIT}/edit")
r = driver.post(f"/ride/{EDIT}/edit", data={"csrf_token": t, "from_place": "Adonis",
    "to_place": "USEK Kaslik", "date": "2027-09-01", "time": "10:30", "seats": "4",
    "note": "changed my mind"}, follow_redirects=True)
html = r.get_data(as_text=True)
check("the ride is updated", "Ride updated" in html and "changed my mind" in html)
check("the new seat count shows", "4 of 4 seats left" in html)

# accept somebody, then try to cut the seats below them
t = token(rider, f"/ride/{EDIT}")
rider.post(f"/ride/{EDIT}/request", data={"csrf_token": t, "message": ""}, follow_redirects=True)
page = driver.get(f"/ride/{EDIT}").get_data(as_text=True)
req_id = re.search(r"/request/(\d+)/accept", page).group(1)
t = token(driver, f"/ride/{EDIT}")
driver.post(f"/request/{req_id}/accept", data={"csrf_token": t}, follow_redirects=True)
t = token(driver, f"/ride/{EDIT}/edit")
r = driver.post(f"/ride/{EDIT}/edit", data={"csrf_token": t, "from_place": "Adonis",
    "to_place": "USEK Kaslik", "date": "2027-09-01", "time": "10:30", "seats": "0",
    "note": ""}, follow_redirects=True)
check("seats cannot be cut below the people already accepted",
      "between 1 and 6" in r.get_data(as_text=True))

# A second passenger on board, so cutting to 1 seat would evict somebody.
t = token(outsider, f"/ride/{EDIT}")
outsider.post(f"/ride/{EDIT}/request", data={"csrf_token": t, "message": ""},
              follow_redirects=True)
page = driver.get(f"/ride/{EDIT}").get_data(as_text=True)
second = re.findall(r"/request/(\d+)/accept", page)[-1]
t = token(driver, f"/ride/{EDIT}")
driver.post(f"/request/{second}/accept", data={"csrf_token": t}, follow_redirects=True)

t = token(driver, f"/ride/{EDIT}/edit")
r = driver.post(f"/ride/{EDIT}/edit", data={"csrf_token": t, "from_place": "Adonis",
    "to_place": "USEK Kaslik", "date": "2027-09-01", "time": "10:30", "seats": "1",
    "note": ""}, follow_redirects=True)
# Jinja escapes the apostrophe, so match on a plain stretch of the sentence.
check("cutting seats below the people on board is refused",
      "go below 2 seats" in r.get_data(as_text=True))

print("\n=== passwords ===")
check("the login page offers a password reset",
      "/forgot" in driver.get("/login", follow_redirects=True).get_data(as_text=True)
      or "/forgot" in app.test_client().get("/login").get_data(as_text=True))

t = token(driver, "/profile/password")
r = driver.post("/profile/password", data={"csrf_token": t, "current": "wrong",
                "password": "brandnew1"}, follow_redirects=True)
check("the wrong current password is refused",
      "your current password" in r.get_data(as_text=True))

t = token(driver, "/profile/password")
r = driver.post("/profile/password", data={"csrf_token": t, "current": "secret123",
                "password": "short"}, follow_redirects=True)
check("a too-short new password is refused", "at least 6" in r.get_data(as_text=True))

t = token(driver, "/profile/password")
r = driver.post("/profile/password", data={"csrf_token": t, "current": "secret123",
                "password": "brandnew1"}, follow_redirects=True)
check("the password changes", "Password changed" in r.get_data(as_text=True))

fresh = app.test_client()
t = token(fresh)
r = fresh.post("/login", data={"csrf_token": t, "email": "driver@uni.edu",
               "password": "secret123"}, follow_redirects=True)
check("the old password stops working", "Wrong email or password" in r.get_data(as_text=True))
t = token(fresh)
r = fresh.post("/login", data={"csrf_token": t, "email": "driver@uni.edu",
               "password": "brandnew1"}, follow_redirects=True)
check("the new password works", "Wrong email or password" not in r.get_data(as_text=True))

print("\n=== reset links ===")
import app as _app
with app.app_context():
    from models import User as _U
    u = _app.db.session.scalar(_app.select(_U).where(_U.email == "rider@uni.edu"))
    good = _app.make_reset_token(u)

anon = app.test_client()
check("a forged token is rejected", "no longer works" in
      anon.get("/reset/not-a-real-token").get_data(as_text=True))
check("a real token opens the form", "Set a new password" in
      anon.get(f"/reset/{good}").get_data(as_text=True))

t = token(anon, f"/reset/{good}")
r = anon.post(f"/reset/{good}", data={"csrf_token": t, "password": "resetpass1"},
              follow_redirects=True)
check("the reset works", "you can log in now" in r.get_data(as_text=True))
check("and the same link cannot be used twice", "no longer works" in
      anon.get(f"/reset/{good}").get_data(as_text=True))

r = anon.post("/forgot", data={"csrf_token": token(anon, "/forgot"),
              "email": "nobody@uni.edu"}, follow_redirects=True)
check("an unknown address gets the same answer", "On its way" in r.get_data(as_text=True))

print("\n=== university addresses only ===")
_app.ALLOWED_EMAIL_DOMAINS = ["net.usek.edu.lb", "usek.edu.lb"]

strict = app.test_client()
t = token(strict, "/signup")
r = strict.post("/signup", data={"csrf_token": t, "email": "someone@gmail.com",
                "password": "secret123"}, follow_redirects=True)
check("an outside address is turned away",
      "Use your USEK address" in r.get_data(as_text=True))

# A lookalike domain must not slip through on a careless "ends with" test.
t = token(strict, "/signup")
r = strict.post("/signup", data={"csrf_token": t, "email": "me@notusek.edu.lb",
                "password": "secret123"}, follow_redirects=True)
check("a lookalike domain is turned away too",
      "Use your USEK address" in r.get_data(as_text=True))

t = token(strict, "/signup")
r = strict.post("/signup", data={"csrf_token": t, "email": "angy.s.alazzi@net.usek.edu.lb",
                "password": "secret123"}, follow_redirects=True)
check("a student address is accepted", "Tell us who you are" in r.get_data(as_text=True))

staff = app.test_client()
t = token(staff, "/signup")
r = staff.post("/signup", data={"csrf_token": t, "email": "teacher@usek.edu.lb",
               "password": "secret123"}, follow_redirects=True)
check("a staff address is accepted", "Tell us who you are" in r.get_data(as_text=True))

# Logging in is checked too, not just signing up. An account made while the
# domain list was open must stop working once the list is narrowed again.
outsider = app.test_client()
t = token(outsider, "/login")
r = outsider.post("/login", data={"csrf_token": t, "email": "driver@uni.edu",
                  "password": "secret123"}, follow_redirects=True)
body = r.get_data(as_text=True)
check("an outside address cannot log in either", "Use your USEK address" in body)
check("and it is turned away before any password is checked",
      "Wrong email or password" not in body)

t = token(outsider, "/login")
r = outsider.post("/login", data={"csrf_token": t, "email": "teacher@usek.edu.lb",
                  "password": "secret123"}, follow_redirects=True)
check("a USEK address still gets in", "Tell us who you are" in r.get_data(as_text=True))
_app.ALLOWED_EMAIL_DOMAINS = []

print("\n=== past rides ===")
t = token(driver, "/post")
r = driver.post("/post", data={
    "csrf_token": t, "from_place": "Byblos", "to_place": "USEK",
    "date": "2020-01-01", "time": "08:00", "seats": "1", "note": "",
}, follow_redirects=True)
check("a departure time in the past is refused", "already passed" in r.get_data(as_text=True))

print("\n" + "=" * 50)
if failures:
    print(f"{len(failures)} FAILED: " + ", ".join(failures))
    sys.exit(1)
print("All checks passed.")
