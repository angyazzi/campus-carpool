# Campus Carpool Board

A website where university students share rides to and from campus.

Students who drive post the rides they are already taking. Students who need a
ride ask to join. **The driver always decides who gets in** — it is not first
come, first served.

Built with **Flask** (Python) and **SQLAlchemy**, with Jinja templates and
plain CSS. It runs on SQLite on a laptop and on PostgreSQL when deployed to
Render, with no code changes.

---

## 1. The idea

Many students drive to campus alone while others struggle to find transport.
This board connects them.

1. A driver posts a ride: from where, to where, when, how many seats.
2. The ride appears on the board for everyone.
3. A student who needs a seat sends a **request**, with an optional message.
4. The driver opens the requester's profile, reads who they are, and chooses
   **Accept** or **Reject**.
5. Once accepted, the two students can see each other's phone numbers and
   arrange the ride over WhatsApp.

There is only one kind of account. The same student is a *driver* when they
post a ride and a *passenger* when they ask for a seat on someone else's.

---

## 2. Running it on your own machine

You need Python 3.9 or newer. Nothing else — no database to install, no keys
to configure.

```bash
# 1. get the code
git clone https://github.com/angyazzi/campus-carpool.git
cd campus-carpool

# 2. make a virtual environment and install the libraries
python3 -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. run it
python app.py
```

Open **http://127.0.0.1:8010**.

The first time it starts, it creates a SQLite file at `instance/carpool.db`
with the three tables. To wipe everything and start fresh, delete that file.

> **To try the accept/reject flow you need two accounts.** Use a normal window
> and a private/incognito window side by side: sign up as two different
> students, post a ride in one, request it from the other.

### Running the tests

```bash
python test_flow.py
```

This walks the whole flow with three students and checks 39 things, including
that a phone number never appears in a page before the request is accepted.

---

## 3. Accounts and profiles

Students sign up with an email and a password. The password is never stored —
only a salted PBKDF2 hash of it (`models.py`, `User.set_password`).

Straight after signing up they must fill in their profile. Every page is
wrapped in a `@profile_required` check that sends them back to the form until
it is done, because drivers decide based on profiles and an empty one would
make the board useless.

A profile holds:

| Field | Example | Visible to others? |
|---|---|---|
| Full name | Maya Khoury | yes |
| Major | Architecture | yes |
| Year | 3 | yes |
| Short bio | "Quiet rider, always on time." | yes |
| Car model and colour | White Kia Picanto | yes |
| **Phone number (WhatsApp)** | +961 71 111 111 | **no — see section 6** |

Car details are optional; they only matter if the student plans to drive.
Anyone can edit their own profile at any time.

---

## 4. The accept / reject flow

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
- The driver decides each request **one by one, in any order**. No queue, no
  priority.
- **Accepted:** the ride's taken seats go up by one, the passenger sees the
  driver's phone and car, and the driver sees the passenger's phone.
- **Rejected:** the passenger is told, and cannot ask for that same ride
  again. No reason is required — it keeps things simple and polite.
- **When every seat is taken** the ride shows as **Full**. New requests are
  closed and the driver cannot accept anyone else. Requests that were still
  pending stay on the driver's list, marked as waiting, in case a seat frees up.
- **If an accepted passenger cancels**, their seat goes back and the driver
  can accept someone from the pending list.
- A student cannot request their own ride, and can only have one request per
  ride — the database enforces this with a unique constraint on
  `(ride_id, passenger_id)`.
- A driver can **cancel the whole ride**; everyone involved then sees it as
  cancelled.
- A ride is **completed** once its departure time has passed, and drops off
  the board on its own.

### Two people cannot take the same last seat

`accept_request()` in `app.py` loads the ride with `SELECT … FOR UPDATE`, so
the row is locked for the length of the transaction. If a driver taps *Accept*
on two students at the same moment for one remaining seat, the second request
re-counts the seats, finds none left, and is refused with "The ride is already
full."

Seats are never stored as a number that could drift. `Ride.seats_taken` counts
the accepted requests every time it is asked, so the seat count and the
requests can never disagree.

---

## 5. The board

- Every upcoming ride that is **open** or **full**, soonest departure first.
- Each card shows the route, the date and time, the seats left, the driver's
  first name and major, and a status badge.
- Filters: search by place, and pick a date. Both live in the URL, so a
  filtered board can be bookmarked or shared.
- Rides disappear the moment their departure time passes.
- **It updates while you watch it.** `static/js/board.js` asks `/api/rides`
  every 8 seconds and redraws the seat counts and badges, so when a driver
  accepts somebody you see it without reloading. If JavaScript is off, the
  board still works — it just shows the numbers from when the page loaded.

---

## 6. How phone numbers stay private

A phone number is never shown publicly. It becomes visible between a driver
and a passenger *only after the driver accepts that passenger*.

This is not done by hiding things in the page. **The number is never put into
the HTML at all unless the server has checked the two students are on a ride
together.** The check is one function, `can_see_phone()` in `app.py`:

```python
def can_see_phone(viewer, other):
    """Only if the two are on the same ride through an accepted request."""
```

Every page that could show a number calls it first. There are three of them:

| Page | Who sees a number |
|---|---|
| Ride page, driver's view | the phone of each **accepted** passenger |
| Ride page, passenger's view | the driver's phone, only if **my** request is accepted |
| Another student's profile | only if we share an accepted ride |

Because the rule is enforced on the server, there is no way to reach a phone
number by editing the page, reading the HTML source, or calling a URL
directly. Cancel an accepted request and the number stops being sent
immediately — `test_flow.py` checks exactly that.

---

## 7. How the data is organised

Three tables, defined in `models.py`.

### `users`

| Column | Type | Notes |
|---|---|---|
| `id` | int | primary key |
| `email` | string | unique |
| `password_hash` | string | PBKDF2, never the password itself |
| `full_name`, `major`, `year`, `bio` | string | the public profile |
| `car_model`, `car_color` | string | optional |
| `phone` | string | only ever shown via `can_see_phone()` |
| `created_at` | datetime | |

### `rides`

| Column | Type | Notes |
|---|---|---|
| `id` | int | primary key |
| `driver_id` | int | → `users.id` |
| `from_place`, `to_place` | string | |
| `depart_at` | datetime | stored in UTC |
| `seats_total` | int | 1–6 |
| `note` | string | optional |
| `status` | string | `open` or `cancelled` |
| `created_at` | datetime | |

### `requests`

| Column | Type | Notes |
|---|---|---|
| `id` | int | primary key |
| `ride_id` | int | → `rides.id` |
| `passenger_id` | int | → `users.id` |
| `message` | string | optional note to the driver |
| `status` | string | `pending` / `accepted` / `rejected` / `cancelled` |
| `created_at`, `decided_at` | datetime | |

With a **unique constraint on `(ride_id, passenger_id)`** — the database
itself refuses a second request for the same ride.

### What is *not* stored

`seats_taken`, `full` and `completed` are **worked out, not saved**:

```python
seats_taken  = how many requests on this ride are accepted
is_full      = seats_taken == seats_total
has_departed = depart_at < now
```

So nothing has to run in the background to keep rides up to date, and the
numbers can never fall out of step with reality.

### Times

Everything is stored in UTC and converted to Beirut time only when a page is
drawn (`to_local` / `from_local` in `app.py`). That way the site behaves the
same on your laptop as it does on Render's servers, which run in UTC.

---

## 8. What each file does

```
app.py              The whole application: setup, routes, and the rules about
                    who may do what. Laid out in the order the site is used.
models.py           The three database tables, plus small properties like
                    seats_left and the ride's state.
test_flow.py        End-to-end test of the whole flow (39 checks).

templates/
  base.html         Page shell: navigation bar and the toast messages
  _macros.html      Reusable markup: the route diagram, badges, seat pips
  _profile_fields.html  The profile form, shared by setup and edit
  login.html  signup.html  profile_setup.html  profile_edit.html
  board.html        The main board, with search and date filters
  ride.html         One ride — the accept/reject screen. The biggest template.
  my_rides.html     Two tabs: as driver, as passenger
  profile.html      My profile, or someone else's
  error.html        403 / 404 / 400

static/
  css/style.css     The whole design
  js/app.js         Two-tap confirmation, fading toasts
  js/board.js       Polls /api/rides so the board stays current

requirements.txt    Python libraries
render.yaml         Tells Render how to build, run and connect the database
```

`app.py` and `models.py` are the two files worth reading together: one is the
behaviour, the other is the shape of the data.

### The routes

| Method | URL | What it does |
|---|---|---|
| GET/POST | `/signup`, `/login` | accounts |
| POST | `/logout` | |
| GET/POST | `/profile/setup` | the one-time profile form |
| GET | `/` | the board |
| GET | `/api/rides` | seat counts as JSON, for the live board |
| GET/POST | `/post` | post a ride |
| GET | `/ride/<id>` | one ride |
| POST | `/ride/<id>/request` | ask for a seat |
| POST | `/ride/<id>/cancel` | driver calls off the ride |
| POST | `/request/<id>/accept` | **driver accepts** |
| POST | `/request/<id>/reject` | **driver rejects** |
| POST | `/request/<id>/cancel` | passenger backs out |
| GET | `/my-rides` | the two tabs |
| GET | `/profile`, `/profile/edit`, `/user/<id>` | profiles |

Every action that changes something is a **POST**, and every POST carries a
CSRF token checked in `csrf_protect()`. Without it, another website could make
your browser accept or reject requests while you were logged in.

---

## 9. Deploying to Render

The repository contains `render.yaml`, so Render can configure itself.

1. Push the code to GitHub.
2. On [render.com](https://render.com), sign up with your GitHub account.
3. **New +** → **Blueprint** → pick this repository → **Apply**.
4. Render reads `render.yaml` and creates two things on the free plan: a
   PostgreSQL database called `carpool-db`, and a web service called
   `campus-carpool` that runs `gunicorn app:app`.
5. First build takes a few minutes. You then get a URL like
   `https://campus-carpool.onrender.com`.

No environment variables to set by hand: `DATABASE_URL` is filled in from the
database, and `SECRET_KEY` is generated by Render.

### Two things to know about the free plan

- **The service sleeps after 15 minutes of no traffic**, and the next visit
  takes about 50 seconds to wake it. Open your site a couple of minutes before
  presenting so it is already awake.
- **A free PostgreSQL database expires after 30 days.** Create it close to
  when you need it, or be ready to make a new one.

---

## 10. The design

Mobile first, because students will use it on their phones.

Light grey-green background, white rounded cards, soft shadows, one accent
green. Status colours are consistent everywhere: pending is amber, accepted is
green, rejected is red, cancelled and past are grey.

Every ride is drawn as a small **route diagram** — a hollow dot for where it
starts, a dashed line, a filled dot for where it ends — and seats are shown as
**pips**, one per seat, filled in as they are taken. So you can see a ride has
one seat left without reading the words. Times and counts are set in a
monospaced face, like a timetable.

Empty states say what to do next ("No rides yet — be the first to post one!")
and every action confirms itself ("Request sent!", "Passenger accepted").
Actions that cannot be undone ask for a second tap rather than opening a
browser pop-up, which is jarring on a phone.

---

## 11. Deliberately not included

No in-app chat (contact happens over WhatsApp once accepted), no payments or
prices, no maps or GPS, no ratings or reviews, no notifications or emails, and
no admin panel. The project is about one thing: the driver choosing who rides
with them.

---

## 12. Honest limits

Worth knowing, and worth saying out loud if someone asks:

- **Nobody is checked against the university.** Any email can sign up. A real
  deployment would restrict sign-up to the university's email domain and
  require email verification.
- **A cancelled ride does not notify its passengers.** They see it when they
  next open the ride or their *My rides* tab. There are no notifications, by
  design.
- **A rejected student can never ask for that ride again**, even if the driver
  changes their mind. The driver would have to post a new ride.
- **The database tables are created on startup with `db.create_all()`.** That
  is fine for a project this size, but a production app would use migrations
  (Alembic) so the schema can change without losing data.
- **The board filters in Python, not in SQL.** At this scale it makes no
  difference and the code is easier to read; with thousands of rides the
  filtering should move into the query.
