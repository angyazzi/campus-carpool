# USEK Carpool Board

A website where students at the Holy Spirit University of Kaslik share rides
to campus — to **Kaslik** or to **Zahlé**.

Students who drive post the journeys they are already making. Students who
need a ride ask to join. **The driver always decides who gets in** — it is
never first come, first served.

Built with **Flask** (Python), **SQLAlchemy**, Jinja templates, plain CSS and
plain JavaScript. No build step, no npm, no front-end framework.

**Live:** <https://campus-carpool-02vy.onrender.com>

---

## Contents

1. [The idea](#1-the-idea)
2. [Running it on your own machine](#2-running-it-on-your-own-machine)
3. [What it is built with](#3-what-it-is-built-with)
4. [Accounts and profiles](#4-accounts-and-profiles)
5. [The accept / reject flow](#5-the-accept--reject-flow)
6. [The board](#6-the-board)
7. [Maps and live location](#7-maps-and-live-location)
8. [Points and feedback](#8-points-and-feedback)
9. [How phone numbers stay private](#9-how-phone-numbers-stay-private)
10. [How the data is organised](#10-how-the-data-is-organised)
11. [Every page and route](#11-every-page-and-route)
12. [What each file does](#12-what-each-file-does)
13. [The design](#13-the-design)
14. [Deploying to Render](#14-deploying-to-render)
15. [Honest limits](#15-honest-limits)

---

## 1. The idea

Hundreds of USEK students make the same journey every morning, most of them
alone in a car with three empty seats. Meanwhile other students struggle to
get to campus at all. This board connects the two.

1. A driver posts a ride: from where, to where, when, how many seats. They
   can drop two pins on a map so people can see the actual route.
2. The ride appears on the board.
3. A student who needs a seat sends a **request**, with a short message.
4. The driver opens that student's profile — name, major, year, bio, rating —
   and chooses **Accept** or **Reject**.
5. Once accepted, the two can see each other's phone numbers and arrange the
   rest over WhatsApp.

There is only one kind of account. The same student is a *driver* when they
post a ride and a *passenger* when they ask for a seat on someone else's.

---

## 2. Running it on your own machine

You need Python 3.9 or newer. Nothing else — no database to install, no API
keys, no accounts.

```bash
git clone https://github.com/angyazzi/campus-carpool.git
cd campus-carpool

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python app.py
```

Open **<http://127.0.0.1:8010>**.

The first run creates `instance/carpool.db`, a SQLite file holding the four
tables. Delete that file to start over.

> **Sign-up is restricted to USEK addresses** (`@net.usek.edu.lb` for
> students, `@usek.edu.lb` for staff). To use any address while testing,
> start it with the rule switched off:
>
> ```bash
> ALLOWED_EMAIL_DOMAINS= python app.py
> ```

> **To see the accept/reject flow you need two accounts.** Use a normal window
> and a private window side by side.

### Filling the board with something to look at

```bash
python seed.py
```

Eight students, a week of rides to both campuses with their routes pinned,
a mix of pending, accepted and rejected requests, and feedback on the rides
that have already run. Everything is dated relative to today, so the board
is never stale. Run it again and it changes nothing; `python seed.py --wipe`
starts over.

Every seeded account uses the password `carpool123`. Sign in as
`maya.khoury@net.usek.edu.lb` to see a driver with requests waiting, or
`rami.saad@net.usek.edu.lb` to see it from a passenger's side.

To fill the deployed database instead, take the **External Database URL**
from Render and point the script at it:

```bash
DATABASE_URL="postgresql://…" python seed.py
```

### Looking at what is in the database

```bash
python show_db.py              # users, rides, requests and feedback
python show_db.py users        # just one table
```

Read-only. Point it at the deployed database the same way as seed.py:

```bash
DATABASE_URL="postgresql://…" python show_db.py users
```

### Forgotten a demonstration password

The emailed reset link only works if the address is a real mailbox. Accounts
made with an invented address are reset from the command line:

```bash
python reset_password.py                       # lists every account
python reset_password.py a@net.usek.edu.lb newpassword
```

It needs access to the database, so it grants nothing a database
administrator does not already have.

### Running the tests

```bash
python test_flow.py
```

78 checks covering the whole flow: three students sign up, one posts a ride,
the others ask for seats, the driver accepts and rejects, somebody gives up a
seat, feedback is left, the ride is edited, passwords are changed. The checks
worth knowing about are the privacy ones — that a phone number is absent
before acceptance, present after, and absent again once a passenger cancels.

---

## 3. What it is built with

| Layer | What |
|---|---|
| Web framework | **Flask** |
| Database | **SQLAlchemy** — SQLite locally, PostgreSQL on Render |
| Login | Flask-Login, passwords hashed with PBKDF2 |
| Templates | **Jinja** |
| Styling | plain CSS, one file |
| Interactivity | plain JavaScript, no framework |
| Maps | **Leaflet** + **OpenStreetMap** |
| Server | gunicorn |

Only three things load from outside: Google Fonts, Leaflet, and the map
tiles. Everything else is in this repository.

**There is deliberately no build step.** No npm, no bundler, no TypeScript.
Every file can be opened and read as-is.

---

## 4. Accounts and profiles

Students sign up with an email and a password. **The password is never
stored** — only a salted PBKDF2 hash of it (`models.py`, `User.set_password`).

Sign-up is limited to the university's domains. Students are issued
`name@net.usek.edu.lb`; staff addresses drop the `net`. Both are accepted,
and it is a setting rather than a hard-coded rule:

```bash
ALLOWED_EMAIL_DOMAINS=net.usek.edu.lb,usek.edu.lb   # the default
ALLOWED_EMAIL_DOMAINS=                              # empty: allow anybody
```

Straight after signing up a student must fill in their profile. Every page is
wrapped in `@profile_required`, which sends them back to the form until it is
done — drivers decide based on profiles, so an empty one would make the whole
board useless.

| Field | Example | Visible to others? |
|---|---|---|
| Full name | Maya Khoury | yes |
| Major and year | Architecture, Year 3 | yes |
| Short bio | "Quiet rider, always on time." | yes |
| Car model and colour | White Kia Picanto | yes |
| Rating, points, rides driven | ★ 4.6 · 120 pts | yes |
| **Phone number** | +961 71 111 111 | **no — see §9** |

Students can edit their profile, and change their password, at any time.

### Forgotten passwords

`/forgot` sends a reset link. The link is **signed, expires after an hour,
and works only once** — the user's current password hash is part of the
signature, so the moment the password changes every outstanding link for that
account stops working. No table is needed to track them.

Delivery depends on the environment:

| Setting | Behaviour |
|---|---|
| `SMTP_HOST` set | the link is emailed |
| not set | the link is written to the server log |

On a laptop you will find it in the terminal running `app.py`. This is stated
plainly rather than pretended about — see §15.

Asking to reset an address that has no account gives exactly the same answer
as one that does, so the page cannot be used to discover who has an account.

---

## 5. The accept / reject flow

This is the heart of the project.

```
  passenger                       driver
     │
     │  taps "Request seat"
     ▼
  ┌─────────┐   driver taps Accept   ┌──────────┐
  │ PENDING │ ─────────────────────► │ ACCEPTED │  seat taken, numbers shared
  └─────────┘                        └──────────┘
     │   │                                 │
     │   │  driver taps Reject             │  passenger gives up the seat
     │   ▼                                 ▼
     │ ┌──────────┐                  ┌───────────┐
     │ │ REJECTED │ cannot ask again │ CANCELLED │  seat is free again
     │ └──────────┘                  └───────────┘
     │
     └── passenger cancels ────────► CANCELLED  (they may ask again)
```

**Request statuses:** `pending` → `accepted` / `rejected` / `cancelled`
**Ride statuses:** `open` → `full` / `cancelled` / `completed`

The rules, exactly as the site behaves:

- A request always starts as **pending**. Nobody is ever given a seat
  automatically.
- The driver decides each request **one by one, in any order**.
- **Accepted:** seats taken goes up by one, and the two students can see each
  other's phone numbers.
- **Rejected:** the passenger is told and cannot ask for that ride again. No
  reason is required — it keeps things simple and polite.
- **When every seat is taken** the ride shows as **Full**. New requests are
  closed. Requests still pending stay on the driver's list in case a seat
  frees up.
- **If an accepted passenger cancels**, their seat returns and the driver can
  accept somebody else.
- A student cannot request their own ride, and can only have one request per
  ride — the database enforces this with a unique constraint.
- A driver can **edit** a ride (time, seats, note, pins) or **cancel** it.
  Editing cannot cut the seats below the number of people already accepted,
  which would mean silently throwing somebody out of the car.
- A ride is **completed** once its departure time passes, and leaves the board
  on its own.

### Two people cannot take the same last seat

`accept_request()` loads the ride with `SELECT … FOR UPDATE`, locking the row
for the length of the transaction. If a driver taps *Accept* on two students
at the same instant for one remaining seat, the second re-counts the seats,
finds none, and is refused with "The ride is already full."

Seats are never stored as a number that could drift. `Ride.seats_taken` counts
the accepted requests each time it is asked, so the count and the requests can
never disagree.

---

## 6. The board

- Every upcoming ride that is **open** or **full**, soonest first.
- A banner showing how many rides are upcoming, how many seats are free, and
  how many leave today.
- Filters: search by place, pick a date, or tap a campus chip. All of it lives
  in the URL, so a filtered board can be bookmarked or shared.
- Rides vanish the moment their departure time passes.
- **It updates while you watch.** `static/js/board.js` polls `/api/rides`
  every 8 seconds and redraws the seat counts and badges, so when a driver
  accepts somebody you see it without reloading. With JavaScript off the board
  still works — it just shows the numbers from when the page loaded.

---

## 7. Maps and live location

**There is no map API key, and nothing to set up.** Leaflet is a drawing
library loaded from a CDN; OpenStreetMap serves the tiles free and publicly.
Nothing can expire, run out of credit, or need a card on file.

**Picking a route.** On *Post a ride* the driver taps the map twice to drop a
pick-up pin and a destination pin, with ⚑ Kaslik and ⚑ Zahlé shortcut buttons.
Both pins are draggable. The map is optional — a ride typed without touching
it saves fine and simply shows no map.

**Live location.** A driver can switch on live sharing for a single ride.
Their browser reports its position with `watchPosition`, and anybody looking
at that ride sees the marker move, so they can judge whether the route really
passes their corner before asking for a seat.

Three things keep this from being a tracking device:

- it is **off until the driver turns it on**, per ride, for themselves
- **only the latest point is stored** — there is no history to mine
- it **goes quiet on its own** two minutes after the last update, and is
  ignored entirely once the ride has departed

Switching it off deletes the stored point.

---

## 8. Points and feedback

**Points** thank the students who do the driving:

| | |
|---|---|
| Completing a ride | **+10** |
| Each student carried | **+15** |

Totals are **worked out from the rides themselves**, never stored, so nobody
can inflate them. `/drivers` ranks everyone, with a podium for the top three,
and the tiers Bronze (100), Silver (250) and Gold (500). At the end of a year
the university has an honest list of who actually did the driving.

**Feedback** is a score out of 5 with an optional comment. It can only be left
between two people who genuinely travelled together, only after the ride has
departed, and only once per person. A driver who carried three passengers
rates all three separately. The average appears on the profile, which is what
the next driver reads before deciding whether to accept them.

The stars are radio buttons styled with CSS, so they work with the keyboard
and without JavaScript.

---

## 9. How phone numbers stay private

A phone number is never shown publicly. It becomes visible between a driver
and a passenger **only after the driver accepts that passenger**.

This is not done by hiding things in the page. **The number is never put into
the HTML at all** unless the server has checked that the two students are on a
ride together. The check is one function, `can_see_phone()` in `app.py`:

```python
def can_see_phone(viewer, other):
    """Only if the two are on the same ride through an accepted request."""
```

Every page that could show a number calls it first:

| Page | Who sees a number |
|---|---|
| Ride page, driver's view | the phone of each **accepted** passenger |
| Ride page, passenger's view | the driver's phone, if **my** request is accepted |
| Another student's profile | only if we share an accepted ride |

Because the rule runs on the server, there is no way to reach a phone number
by editing the page, reading the source, or calling a URL directly. Cancel an
accepted request and the number stops being sent immediately — `test_flow.py`
checks exactly that.

---

## 10. How the data is organised

Four tables, defined in `models.py`.

### `users`

| Column | Notes |
|---|---|
| `id` | primary key |
| `email` | unique |
| `password_hash` | PBKDF2 — never the password |
| `full_name`, `major`, `year`, `bio` | the public profile |
| `car_model`, `car_color` | optional |
| `phone` | only ever reaches a page via `can_see_phone()` |
| `created_at` | |

### `rides`

| Column | Notes |
|---|---|
| `id` | primary key |
| `driver_id` | → `users.id` |
| `from_place`, `to_place` | |
| `depart_at` | stored in UTC |
| `seats_total` | 1–6 |
| `note` | optional |
| `status` | `open` or `cancelled` |
| `from_lat`, `from_lng`, `to_lat`, `to_lng` | the two pins, all four or none |
| `live_on`, `live_lat`, `live_lng`, `live_at` | live sharing |
| `created_at` | |

### `requests`

| Column | Notes |
|---|---|
| `id` | primary key |
| `ride_id`, `passenger_id` | |
| `message` | optional note to the driver |
| `status` | `pending` / `accepted` / `rejected` / `cancelled` |
| `created_at`, `decided_at` | |

Unique on **`(ride_id, passenger_id)`** — the database itself refuses a second
request for the same ride.

### `feedback`

| Column | Notes |
|---|---|
| `id` | primary key |
| `ride_id`, `author_id`, `about_id` | who rated whom, on which ride |
| `rating` | 1–5 |
| `comment` | optional |
| `created_at` | |

Unique on **`(ride_id, author_id, about_id)`** — one review per person per
ride, not one per ride, so a driver can rate every passenger they carried.

### What is deliberately *not* stored

```
seats_taken  = how many requests on this ride are accepted
is_full      = seats_taken == seats_total
has_departed = depart_at < now
points       = rides completed × 10  +  students carried × 15
rating       = average of the feedback received
```

All computed on read. Nothing has to run in the background, and these numbers
can never fall out of step with what actually happened.

### Times

Everything is stored in UTC and converted to Beirut time only when a page is
drawn (`to_local` / `from_local`). The site behaves the same on a laptop in
Lebanon as on Render's servers, which run in UTC.

### Changing the database after it exists

`db.create_all()` builds tables that are missing but never alters one that
exists. Two helpers in `app.py` close that gap on every boot:

- `add_missing_columns()` — asks the live database what columns it has and
  adds any the models have gained. New columns are nullable, so existing rows
  are untouched.
- `repair_stale_constraints()` — rebuilds a table whose uniqueness rule has
  changed, and **only while it is empty**, so nothing anyone wrote is lost.

A larger project would use Alembic migrations. At this size these are the
honest version of the same idea.

---

## 11. Every page and route

| Method | URL | What it does |
|---|---|---|
| GET | `/` | the landing page |
| GET/POST | `/signup`, `/login` | accounts |
| POST | `/logout` | |
| GET/POST | `/forgot`, `/reset/<token>` | password reset |
| GET/POST | `/profile/password` | change password |
| GET/POST | `/profile/setup` | the one-time profile form |
| GET | `/board` | the board |
| GET | `/api/rides` | seat counts as JSON, for the live board |
| GET/POST | `/post` | post a ride |
| GET/POST | `/ride/<id>/edit` | **driver edits the ride** |
| GET | `/ride/<id>` | one ride |
| POST | `/ride/<id>/request` | ask for a seat |
| POST | `/ride/<id>/cancel` | driver calls off the ride |
| POST | `/request/<id>/accept` | **driver accepts** |
| POST | `/request/<id>/reject` | **driver rejects** |
| POST | `/request/<id>/cancel` | passenger backs out |
| POST | `/ride/<id>/live` | driver switches live sharing on or off |
| POST | `/ride/<id>/ping` | the driver's browser reporting a position |
| GET | `/ride/<id>/live.json` | where the driver is now |
| POST | `/ride/<id>/feedback` | leave a rating |
| GET | `/drivers` | the points standings |
| GET | `/my-rides` | two tabs: as driver, as passenger |
| GET | `/profile`, `/profile/edit`, `/user/<id>` | profiles |

Every action that changes something is a **POST** carrying a CSRF token,
checked in `csrf_protect()`. Forms send it as a hidden field; the one endpoint
that posts JSON sends the same token as an `X-CSRF-Token` header. Without this
another website could make your browser accept or reject requests while you
were logged in.

---

## 12. What each file does

```
app.py              The whole application: setup, routes, and the rules about
                    who may do what. Laid out in the order the site is used.
models.py           The four tables, plus the properties that compute seats,
                    ride state, points and ratings.
test_flow.py        End-to-end test of everything (78 checks).

templates/
  base.html         Page shell: the floating navigation pill and the toasts
  _logo.html        The USEK mark — the "U" drawn as a road
  _car.html         The car that drives in on the landing page
  _macros.html      Reusable markup: route diagram, badges, seat pips
  _profile_fields.html  The profile form, shared by setup and edit
  landing.html      The front page
  login.html  signup.html  forgot.html  reset.html  password.html
  profile_setup.html  profile_edit.html  profile.html
  board.html        The board, with the banner, filters and campus chips
  ride.html         One ride — accept/reject, the map, live location,
                    feedback. The biggest template.
  my_rides.html     Two tabs: as driver, as passenger
  drivers.html      Points standings, with a podium
  error.html        403 / 404 / 400

static/
  css/style.css     The whole design, in one commented file
  js/app.js         The landing sequence, scroll reveals, burger menu,
                    counters, two-tap confirmations
  js/board.js       Polls /api/rides so the board stays current
  js/maps.js        Leaflet: pin picking, the route, live tracking

seed.py             Fills the board with believable data for a demonstration
reset_password.py   Sets a password from the command line, for accounts whose
                    address cannot receive mail
show_db.py          Prints the contents of the database, read-only
requirements.txt    Python libraries
render.yaml         Tells Render how to build, run and connect the database
```

`app.py` and `models.py` are the two files worth reading together: one is the
behaviour, the other is the shape of the data.

---

## 13. The design

Royal blue and white — the university's colours — with gold used only as a
touch: the campus stops, a pending badge, the one button that matters on a
screen. Mobile first, because students will use this on their phones.

The logo is the university's own idea redrawn as SVG: the **"U" of USEK as a
road**, with a gold kerb and dashed lane markings, under the open-book swoosh.
That road motif runs through the whole site — every ride is drawn as a small
route diagram with a hollow dot for the start and a gold dot for the
destination, and seats appear as **pips**, one per seat, filled in as they are
taken, so you can see a ride has one seat left without reading the words.

The landing page opens with a page-load sequence: a car drives in from the
right, and as it parks the headline rises a line at a time, then the lede,
then the search bar. Everything else arrives as you scroll.

Status colours are consistent everywhere: pending is outlined gold, accepted
is solid royal, rejected is wine, cancelled and past are grey. Empty states
have a car driving across them and two real next moves rather than one grey
sentence. Actions that cannot be undone ask for a second tap instead of a
browser pop-up, which is jarring on a phone.

Everything respects `prefers-reduced-motion`: the car parks instantly, the
reveals are simply there, and nothing loops.

---

## 14. Deploying to Render

The repository contains `render.yaml`, so Render configures itself.

1. Push to GitHub.
2. On [render.com](https://render.com), sign up with your GitHub account.
3. **New +** → **Blueprint** → pick this repository → **Apply**.
4. Render creates two free resources: a PostgreSQL database `carpool-db`, and
   a web service `campus-carpool` running `gunicorn app:app`.

`DATABASE_URL` is filled in from the database and `SECRET_KEY` is generated,
so there is nothing to configure by hand. Optional settings:

| Variable | Purpose |
|---|---|
| `ALLOWED_EMAIL_DOMAINS` | restrict sign-up (default `net.usek.edu.lb,usek.edu.lb`) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | send reset emails |

### Two things about the free plan

- **The service sleeps after 15 minutes of no traffic**, and the next visit
  takes about 50 seconds to wake it. Open the site a few minutes before
  presenting.
- **A free PostgreSQL database expires after 30 days.**

---

## 15. Honest limits

Worth knowing, and worth saying out loud if someone asks.

- **Email addresses are not verified.** Sign-up is limited to the USEK
  domains, but nothing is sent to the address and nothing is clicked, so a
  person could invent a name at the right domain. Proving somebody really
  holds the mailbox means emailing them a code, which needs a mail service.
  Proving they are a current student means signing in through the
  university's own system, which only USEK's IT department can enable.
- **Password reset needs SMTP configured.** Without it the link is written to
  the server log rather than emailed. The token itself is real — signed,
  expiring, single-use — but delivery is the part that needs an account
  somewhere.
- **There is no in-app chat.** Once a request is accepted the two students
  exchange phone numbers and talk on WhatsApp. This is deliberate: the
  interesting problem here is *who may contact whom, and when*, and the site
  solves that. A driver with several passengers can make a group themselves.
- **A cancelled ride does not notify its passengers.** They see it when they
  next open the ride or their *My rides* tab. There are no notifications, by
  design.
- **A rejected student can never ask for that ride again**, even if the driver
  changes their mind. The driver would have to post a new ride.
- **The route on the map is a straight line** between the two pins, not a line
  that follows roads. Road-following needs a routing service — one more moving
  part for a cosmetic gain.
- **Live location is visible to every logged-in student**, not only to accepted
  passengers. That is the point of it — you watch the car approach to decide
  whether to ask — but it is a deliberate trade, and the driver opts in each
  time.
- **The board filters in Python, not in SQL.** At this scale it makes no
  difference and the code is easier to read; with thousands of rides the
  filtering should move into the query.
