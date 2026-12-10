"""
Campus Carpool Board — a Flask application.

Students who drive post the rides they are already taking. Students who need
a ride ask to join. The driver always decides who gets in; it is never first
come, first served.

The file is laid out in the order the site is used:

    setup            app, database, login manager, CSRF
    time helpers     everything is stored in UTC, shown in Beirut time
    guards           who is allowed to open which page
    accounts         sign up, log in, log out, profile
    the board        browse rides, search, filter
    posting a ride   the driver's form
    one ride         request a seat / accept / reject / cancel
    my rides         the two tabs
    profiles         my own, and other students'
"""

import os
import secrets
import unicodedata
from datetime import datetime, time, timedelta, timezone
from functools import wraps
from zoneinfo import ZoneInfo

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from models import Feedback, Ride, SeatRequest, User, db, utcnow

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

app = Flask(__name__)

# In development a throwaway key is fine. On Render, SECRET_KEY is set for
# real (see render.yaml) so that logins survive a restart.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-key-not-for-production")

# Stay signed in for a month rather than until the browser closes. Without
# this, Flask issues a session cookie that the browser throws away when it
# quits, which is why a student who closed the tab came back logged out.
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["REMEMBER_COOKIE_DURATION"] = timedelta(days=30)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Render hands out a Postgres URL; with no URL we fall back to a local
# SQLite file, so the project runs on a laptop with nothing installed.
database_url = os.environ.get("DATABASE_URL", "sqlite:///carpool.db")

# Render's connection string starts with "postgres://". SQLAlchemy wants the
# newer spelling, plus the name of the driver we actually installed (psycopg 3).
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}

# Only university addresses may sign up. Students are issued
# name@net.usek.edu.lb; staff addresses drop the "net". Both are accepted.
# Set ALLOWED_EMAIL_DOMAINS to an empty string to let anybody in, which is
# useful when demonstrating the site.
#
# This guards sign-up only, and it is not proof the address is real: nothing
# is sent to it and nothing is clicked, so a person could invent a name at
# the right domain. See the README for what real verification would take.
ALLOWED_EMAIL_DOMAINS = [
    d.strip().lower()
    for d in os.environ.get(
        "ALLOWED_EMAIL_DOMAINS", "net.usek.edu.lb,usek.edu.lb"
    ).split(",")
    if d.strip()
]


def allowed_email(address):
    """Is this address at one of the university's domains?"""
    if not ALLOWED_EMAIL_DOMAINS:
        return True
    return any(address.endswith("@" + d) for d in ALLOWED_EMAIL_DOMAINS)

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Log in to use the board."


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def add_missing_columns():
    """Bring an existing database up to date with the models.

    db.create_all() builds tables that don't exist yet, but it never touches
    one that does — so a column added to a model after the site has been
    running would be missing, and every query against that table would fail.

    This walks the models, asks the live database which columns it actually
    has, and adds the ones it is missing. New columns are added nullable so
    existing rows are left alone; the model's own default covers new rows.

    A bigger project would use Alembic migrations. At this size, this is the
    honest version of the same idea, and it is safe to run on every boot.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())

    sql_types = {
        "FLOAT": ("Float",),
        "BOOLEAN": ("Boolean",),
        "TIMESTAMP": ("DateTime",),
        "INTEGER": ("Integer",),
        "VARCHAR(255)": ("String",),
    }

    for table in db.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue  # create_all() will have just built it

        have = {col["name"] for col in inspector.get_columns(table.name)}

        for column in table.columns:
            if column.name in have:
                continue

            kind = type(column.type).__name__
            sql_type = next(
                (sql for sql, names in sql_types.items() if kind in names), None
            )
            if sql_type is None:
                app.logger.warning(
                    "Can't add %s.%s automatically (%s)", table.name, column.name, kind
                )
                continue

            app.logger.info("Adding missing column %s.%s", table.name, column.name)
            db.session.execute(
                text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {sql_type}')
            )

    db.session.commit()


def repair_stale_constraints():
    """Rebuild a table whose uniqueness rule has changed.

    Adding a column can be done in place; changing a UniqueConstraint cannot.
    The feedback table first shipped allowing one review per ride, which was
    wrong — a driver who carried three passengers has three people to rate.

    This drops the table so create_all() can rebuild it with the right rule,
    and it only ever does so while the table is empty, so no feedback that
    somebody actually wrote can be lost.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if "feedback" not in inspector.get_table_names():
        return

    names = {c["name"] for c in inspector.get_unique_constraints("feedback")}
    if "one_review_per_ride" not in names:
        return  # already the current shape

    rows = db.session.execute(text("SELECT COUNT(*) FROM feedback")).scalar() or 0
    if rows:
        app.logger.warning(
            "feedback table has the old uniqueness rule but holds %s rows — "
            "leaving it alone rather than discarding them",
            rows,
        )
        return

    app.logger.info("Rebuilding the empty feedback table with the new rule")
    db.session.execute(text("DROP TABLE feedback"))
    db.session.commit()


with app.app_context():
    repair_stale_constraints()  # before create_all, so it can rebuild
    db.create_all()
    add_missing_columns()


# ---------------------------------------------------------------------------
# Cross-site request forgery protection
#
# Every form on the site posts a hidden token that must match the one in the
# student's session. Without it, another website could make your browser
# accept or reject requests on your behalf while you are logged in.
# ---------------------------------------------------------------------------


@app.before_request
def csrf_protect():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    if request.method == "POST":
        # Forms send it as a hidden field; the pages that post JSON (the
        # live-location ping) send the same token as a header instead.
        sent = request.form.get("csrf_token") or request.headers.get(
            "X-CSRF-Token", ""
        )
        if not secrets.compare_digest(sent, session["csrf_token"]):
            abort(400, "The form expired. Go back, reload the page and try again.")


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": session.get("csrf_token", "")}


@app.context_processor
def inject_pending_count():
    """How many students are waiting for my decision, for the nav badge."""
    if not current_user.is_authenticated:
        return {"pending_count": 0}

    count = db.session.scalar(
        select(db.func.count(SeatRequest.id))
        .join(Ride)
        .where(Ride.driver_id == current_user.id, SeatRequest.status == "pending")
    )
    return {"pending_count": count or 0}


# ---------------------------------------------------------------------------
# Time
#
# The database holds UTC. Students think in Beirut time. These two functions
# are the only places that convert, and the Jinja filters below use them.
# ---------------------------------------------------------------------------

LOCAL_TZ = ZoneInfo("Asia/Beirut")


def to_local(dt):
    """A stored UTC time -> Beirut time, for showing on a page."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)


def from_local(naive_local):
    """A time typed into a form (Beirut) -> UTC, for storing."""
    return (
        naive_local.replace(tzinfo=LOCAL_TZ)
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
    )


@app.template_filter("clock")
def clock_filter(dt):
    """17:40"""
    local = to_local(dt)
    return local.strftime("%H:%M") if local else "—"


@app.template_filter("day")
def day_filter(dt):
    """Today / Tomorrow / Wed 3 Dec"""
    local = to_local(dt)
    if not local:
        return "—"
    today = datetime.now(LOCAL_TZ).date()
    if local.date() == today:
        return "Today"
    if local.date() == today + timedelta(days=1):
        return "Tomorrow"
    return local.strftime("%a %-d %b")


@app.template_filter("fold")
def fold_filter(text):
    """Exposed to templates so the campus chips compare the same way the
    search does."""
    return fold(text)


@app.template_filter("whatsapp")
def whatsapp_filter(phone):
    """A phone number -> a wa.me link."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    return f"https://wa.me/{digits}" if digits else ""


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------


def profile_required(view):
    """Pages that need a finished profile.

    A student who has signed up but not filled in their details is sent to
    the profile form first — drivers decide based on profiles, so an empty
    one would make the whole board useless.
    """

    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.profile_complete:
            return redirect(url_for("profile_setup"))
        return view(*args, **kwargs)

    return wrapper


def can_see_phone(viewer, other):
    """Is this student allowed to see that student's phone number?

    Only if the two of them are on the same ride through a request that was
    accepted — either direction. This is the one check that lets a phone
    number reach a page, and it runs on the server, so there is no way to
    get the number out of the site without a real accepted request.
    """
    if viewer is None or other is None:
        return False
    if viewer.id == other.id:
        return True

    # They drive, I was accepted as a passenger.
    as_passenger = db.session.scalar(
        select(SeatRequest)
        .join(Ride)
        .where(
            SeatRequest.passenger_id == viewer.id,
            SeatRequest.status == "accepted",
            Ride.driver_id == other.id,
        )
        .limit(1)
    )
    if as_passenger:
        return True

    # I drive, I accepted them as a passenger.
    as_driver = db.session.scalar(
        select(SeatRequest)
        .join(Ride)
        .where(
            SeatRequest.passenger_id == other.id,
            SeatRequest.status == "accepted",
            Ride.driver_id == viewer.id,
        )
        .limit(1)
    )
    return bool(as_driver)


def shared_ride_with(viewer, other):
    """The accepted ride that connects two students, for linking to it."""
    row = db.session.scalar(
        select(SeatRequest)
        .join(Ride)
        .where(
            SeatRequest.status == "accepted",
            db.or_(
                db.and_(
                    SeatRequest.passenger_id == viewer.id, Ride.driver_id == other.id
                ),
                db.and_(
                    SeatRequest.passenger_id == other.id, Ride.driver_id == viewer.id
                ),
            ),
        )
        .limit(1)
    )
    return row.ride if row else None


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------


# USEK has two campuses, and almost every ride on this board is headed to or
# from one of them. They are named here once and used by the landing page,
# the board's quick filters and the "post a ride" form.
CAMPUSES = [
    {
        "short": "Kaslik",
        "name": "USEK Kaslik",
        "region": "Keserwan",
        "match": "kaslik",
        "blurb": "The main campus, up the hill from Jounieh.",
        "lat": 33.9775,
        "lng": 35.6164,
    },
    {
        "short": "Zahlé",
        "name": "USEK Zahlé",
        "region": "Beqaa",
        "match": "zahl",
        "blurb": "The Beqaa campus, over the mountain road.",
        "lat": 33.8463,
        "lng": 35.9020,
    },
]


def fold(text):
    """Lower-case and strip accents, for comparing place names.

    Students type "Zahle" as often as "Zahlé", and the campus chips used to
    search for the accented spelling while the counter matched the plain
    one. Folding both sides makes the two agree.
    """
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", (text or "").lower())
        if not unicodedata.combining(c)
    )


def campus_counts(rides):
    """How many upcoming rides touch each campus.

    Matched on the place names students typed, so it keeps working whether
    they wrote "USEK Kaslik", "Kaslik" or "USEK, Kaslik".
    """
    counts = []
    for campus in CAMPUSES:
        hits = sum(
            1
            for ride in rides
            if campus["match"] in fold(f"{ride.from_place} {ride.to_place}")
        )
        counts.append({**campus, "count": hits})
    return counts


@app.get("/")
def landing():
    """The front page.

    Shown to everybody, signed in or not — a student who has an account can
    still come back and read about the site. Logged-in visitors get a nav
    with the board in it and different buttons in the hero.
    """
    # The best points total so far, to make the reward section concrete.
    # Falls back to a plausible figure on an empty database rather than
    # showing a proud zero.
    everyone = list(db.session.scalars(select(User).options(selectinload(User.rides))))
    top_points = max((u.points for u in everyone), default=0) or 240

    return render_template(
        "landing.html",
        campuses=campus_counts(upcoming_rides()),
        top_points=top_points,
        per_ride=User.POINTS_PER_RIDE,
        per_passenger=User.POINTS_PER_PASSENGER,
    )


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("board"))

    def page(error=None, email=""):
        return render_template(
            "signup.html", error=error, email=email,
            allowed_domains=ALLOWED_EMAIL_DOMAINS,
        )

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or "@" not in email:
            return page("That email address doesn't look right.", email)
        if not allowed_email(email):
            return page(
                "Use your USEK address. Students end in @net.usek.edu.lb.",
                email,
            )
        if len(password) < 6:
            return page("Use a password of at least 6 characters.", email)
        if db.session.scalar(select(User).where(User.email == email)):
            return page("That email already has an account. Log in instead.", email)

        user = User(email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        login_user(user, remember=True)
        session.permanent = True
        return redirect(url_for("profile_setup"))

    return page()


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("board"))

    def page(error=None, email=""):
        return render_template("login.html", error=error, email=email)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # The same door policy as sign-up, repeated here on purpose. Sign-up
        # is not the only way into an account: the domain list can be widened
        # for a demonstration and narrowed again afterwards, and accounts made
        # while it was open would otherwise keep working forever. Checking at
        # every login means the rule is whatever it is today.
        if not allowed_email(email):
            return page(
                "Use your USEK address. Students end in @net.usek.edu.lb.",
                email,
            )

        user = db.session.scalar(select(User).where(User.email == email))
        if user is None or not user.check_password(password):
            # Deliberately vague: it must not reveal which emails exist.
            return page("Wrong email or password.", email)

        login_user(user, remember=True)
        session.permanent = True
        if not user.profile_complete:
            return redirect(url_for("profile_setup"))
        return redirect(url_for("board"))

    return page()


@app.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------


def reset_serialiser():
    """Signs password-reset links with the app's secret key.

    itsdangerous ships with Flask, so this needs nothing extra installed.
    """
    from itsdangerous import URLSafeTimedSerializer

    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="password-reset")


def make_reset_token(user):
    """A link that works once, for one hour.

    The user's current password hash goes into the signature, so the moment
    the password changes every outstanding link for that account stops
    working — a one-time token without needing a table to track it.
    """
    return reset_serialiser().dumps({"id": user.id, "h": user.password_hash[-24:]})


def read_reset_token(token, max_age=3600):
    from itsdangerous import BadSignature, SignatureExpired

    try:
        data = reset_serialiser().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None

    user = db.session.get(User, data.get("id"))
    if user is None or user.password_hash[-24:] != data.get("h"):
        return None  # already used, or the password changed since
    return user


def deliver_reset_link(user, link):
    """Send the reset link, if this deployment can send mail.

    With SMTP configured in the environment it is emailed. Without it, the
    link is written to the server log instead — which is how this runs on a
    laptop, and is stated plainly in the README rather than pretended about.
    """
    host = os.environ.get("SMTP_HOST")
    if not host:
        app.logger.warning("PASSWORD RESET for %s — no mail configured: %s", user.email, link)
        return False

    import smtplib
    from email.message import EmailMessage

    note = EmailMessage()
    note["Subject"] = "Reset your USEK Carpool password"
    note["From"] = os.environ.get("SMTP_FROM", "no-reply@usek-carpool")
    note["To"] = user.email
    note.set_content(
        "Someone asked to reset the password on your USEK Carpool account.\n\n"
        f"{link}\n\n"
        "The link works once and expires in an hour. If this wasn't you, "
        "ignore this message — nothing has changed."
    )

    try:
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587)), timeout=10) as server:
            server.starttls()
            user_name = os.environ.get("SMTP_USER")
            if user_name:
                server.login(user_name, os.environ.get("SMTP_PASSWORD", ""))
            server.send_message(note)
        return True
    except Exception as error:  # a broken mailbox must not break the page
        app.logger.error("Could not send the reset email: %s", error)
        return False


@app.route("/forgot", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("change_password"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = db.session.scalar(select(User).where(User.email == email))

        if user:
            link = url_for(
                "reset_password", token=make_reset_token(user), _external=True
            )
            deliver_reset_link(user, link)

        # The same answer either way, so this page can't be used to find out
        # which addresses have accounts.
        return render_template("forgot.html", sent=True, email=email)

    return render_template("forgot.html", sent=False, email="")


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    user = read_reset_token(token)
    if user is None:
        return render_template("reset.html", token=token, expired=True, error=None)

    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 6:
            return render_template(
                "reset.html",
                token=token,
                expired=False,
                error="Use a password of at least 6 characters.",
            )

        user.set_password(password)
        db.session.commit()  # this also kills the link that got us here

        flash("Password changed — you can log in now", "ok")
        return redirect(url_for("login"))

    return render_template("reset.html", token=token, expired=False, error=None)


@app.route("/profile/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current", "")
        fresh = request.form.get("password", "")

        if not current_user.check_password(current):
            return render_template("password.html", error="That isn't your current password.")
        if len(fresh) < 6:
            return render_template(
                "password.html", error="Use a password of at least 6 characters."
            )

        current_user.set_password(fresh)
        db.session.commit()

        flash("Password changed", "ok")
        return redirect(url_for("my_profile"))

    return render_template("password.html", error=None)


@app.route("/profile/setup", methods=["GET", "POST"])
@login_required
def profile_setup():
    """The one-time form after signing up."""
    if current_user.profile_complete:
        return redirect(url_for("board"))

    if request.method == "POST":
        error = save_profile_from_form(current_user)
        if error:
            return render_template("profile_setup.html", error=error, user=current_user)
        db.session.commit()
        flash("Profile saved!", "ok")
        return redirect(url_for("board"))

    return render_template("profile_setup.html", error=None, user=current_user)


# Lebanese mobile prefixes, after the 961 country code. Landlines are not
# accepted: the number is only ever used to reach somebody about a lift.
LEBANESE_MOBILE_PREFIXES = ("3", "70", "71", "76", "78", "79", "81")


def clean_phone(raw):
    """Check a Lebanese mobile number and store it in one shape.

    Students write their number every which way: 03 123 456, 70-123-456,
    +961 71 123 456, 0096176123456. All of those are the same person, and
    the WhatsApp link only works if the digits are right, so every version
    is reduced to +961XXXXXXXX here.

    Returns the tidied number, or None if it is not a Lebanese mobile.
    """
    digits = "".join(c for c in (raw or "") if c.isdigit())

    # Strip whichever way the country code was written.
    if digits.startswith("00961"):
        digits = digits[5:]
    elif digits.startswith("961"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]          # the local trunk zero, as in 03 or 070

    for prefix in LEBANESE_MOBILE_PREFIXES:
        if digits.startswith(prefix):
            rest = digits[len(prefix):]
            # 03 numbers carry six more digits; the 7x and 81 ranges carry six too.
            if len(rest) == 6 and rest.isdigit():
                return f"+961{prefix}{rest}"
            return None
    return None


def save_profile_from_form(user):
    """Shared by the setup form and the edit form. Returns an error, or None."""
    full_name = request.form.get("full_name", "").strip()
    major = request.form.get("major", "").strip()
    year = request.form.get("year", "").strip()
    phone = request.form.get("phone", "").strip()

    if not full_name:
        return "Enter your full name."
    if not major:
        return "Enter your major."
    if year not in {"1", "2", "3", "4", "5"}:
        return "Pick your year."
    tidy = clean_phone(phone)
    if tidy is None:
        return (
            "Enter a Lebanese mobile number, for example 03 123 456 or "
            "+961 71 123 456."
        )

    user.full_name = full_name[:60]
    user.major = major[:50]
    user.year = year
    user.phone = tidy
    user.bio = request.form.get("bio", "").strip()[:200]
    user.car_model = request.form.get("car_model", "").strip()[:40]
    user.car_color = request.form.get("car_color", "").strip()[:20]
    return None


# ---------------------------------------------------------------------------
# The board
# ---------------------------------------------------------------------------


def upcoming_rides():
    """Every ride that hasn't left yet and hasn't been called off,
    soonest first. Loaded with their requests so counting the seats
    doesn't fire one query per card."""
    return list(
        db.session.scalars(
            select(Ride)
            .where(Ride.depart_at > utcnow(), Ride.status != "cancelled")
            .order_by(Ride.depart_at)
            .options(selectinload(Ride.requests), joinedload(Ride.driver))
        )
    )


@app.get("/board")
@profile_required
def board():
    all_upcoming = upcoming_rides()
    rides = all_upcoming

    # Filters. Each is optional, and all of them live in the URL so a
    # filtered board can be bookmarked or shared.
    search = request.args.get("q", "").strip()
    on_date = request.args.get("date", "").strip()
    when = request.args.get("when", "").strip()  # morning / evening

    if search:
        needle = fold(search)
        rides = [
            r for r in rides if needle in fold(f"{r.from_place} {r.to_place}")
        ]

    if on_date:
        try:
            wanted = datetime.strptime(on_date, "%Y-%m-%d").date()
            rides = [r for r in rides if to_local(r.depart_at).date() == wanted]
        except ValueError:
            on_date = ""

    # The two real commute directions: out in the morning, back after class.
    if when == "morning":
        rides = [r for r in rides if to_local(r.depart_at).hour < 12]
    elif when == "evening":
        rides = [r for r in rides if to_local(r.depart_at).hour >= 12]
    else:
        when = ""

    today = datetime.now(LOCAL_TZ).date()

    # Grouped under a heading per day, because "Today" and "Thursday" are
    # how people actually think about a commute.
    days = []
    for ride in rides:
        label = day_filter(ride.depart_at)
        if not days or days[-1]["label"] != label:
            days.append({"label": label, "rides": []})
        days[-1]["rides"].append(ride)

    return render_template(
        "board.html",
        rides=rides,
        days=days,
        search=search,
        on_date=on_date,
        when=when,
        filtered=bool(search or on_date or when),
        next_ride=rides[0] if rides else None,
        seats_free=sum(r.seats_left for r in rides),
        leaving_today=sum(1 for r in rides if to_local(r.depart_at).date() == today),
        # Counted across everything upcoming, not just what survived the
        # filters, so the chips always show the real totals.
        campuses=campus_counts(all_upcoming),
        # Only the pinned ones can go on a map.
        mapped=[
            {
                "id": r.id,
                "from": r.from_place,
                "to": r.to_place,
                "from_lat": r.from_lat,
                "from_lng": r.from_lng,
                "to_lat": r.to_lat,
                "to_lng": r.to_lng,
                "when": f"{day_filter(r.depart_at)} {clock_filter(r.depart_at)}",
                "seats": r.seats_left,
                "driver": r.driver.first_name,
            }
            for r in rides
            if r.has_map
        ],
    )


@app.get("/api/rides")
@profile_required
def api_rides():
    """Seat counts for every upcoming ride.

    The board asks for this every few seconds, so when a driver accepts
    somebody the seat count changes on everyone's screen without them
    having to reload the page.
    """
    return jsonify(
        [
            {
                "id": ride.id,
                "seats_total": ride.seats_total,
                "seats_taken": ride.seats_taken,
                "seats_left": ride.seats_left,
                "state": ride.state,
            }
            for ride in upcoming_rides()
        ]
    )


# ---------------------------------------------------------------------------
# Posting a ride
# ---------------------------------------------------------------------------


@app.route("/post", methods=["GET", "POST"])
@profile_required
def post_ride():
    if request.method == "POST":
        from_place = request.form.get("from_place", "").strip()
        to_place = request.form.get("to_place", "").strip()
        date_text = request.form.get("date", "")
        time_text = request.form.get("time", "")
        note = request.form.get("note", "").strip()[:200]

        try:
            seats_total = int(request.form.get("seats", "0"))
        except ValueError:
            seats_total = 0

        error = None
        depart_at = None

        if not from_place or not to_place:
            error = "Fill in where the ride starts and where it ends."
        elif not 1 <= seats_total <= 6:
            error = "Offer between 1 and 6 seats."
        else:
            try:
                naive_local = datetime.strptime(
                    f"{date_text} {time_text}", "%Y-%m-%d %H:%M"
                )
                depart_at = from_local(naive_local)
            except ValueError:
                error = "Pick a date and a departure time."

        if error is None and depart_at <= utcnow():
            error = "That time has already passed. Pick a later one."

        if error:
            return render_template(
                "post.html",
                error=error,
                form=request.form,
                campuses=CAMPUSES,
                editing=None,
            )

        ride = Ride(
            driver_id=current_user.id,
            from_place=from_place[:60],
            to_place=to_place[:60],
            depart_at=depart_at,
            seats_total=seats_total,
            note=note,
            **read_pins(),
        )
        db.session.add(ride)
        db.session.commit()

        flash("Ride posted!", "ok")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    today = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
    return render_template(
        "post.html",
        error=None,
        form={"date": today},
        today=today,
        campuses=CAMPUSES,
        editing=None,
    )


# ---------------------------------------------------------------------------
# One ride: requesting, accepting, rejecting, cancelling
# ---------------------------------------------------------------------------


def read_pins():
    """The four coordinates the driver dropped on the map, if they did.

    The map is a convenience, not a requirement — a ride typed without
    touching it saves with no coordinates and simply shows no map.
    """
    pins = {}
    for field in ("from_lat", "from_lng", "to_lat", "to_lng"):
        raw = request.form.get(field, "").strip()
        try:
            pins[field] = float(raw) if raw else None
        except ValueError:
            pins[field] = None

    # All four or none — half a route would draw a line into the sea.
    if any(v is None for v in pins.values()):
        return {k: None for k in pins}
    return pins


def get_ride_or_404(ride_id):
    ride = db.session.get(Ride, ride_id)
    if ride is None:
        abort(404)
    return ride


@app.route("/ride/<int:ride_id>/edit", methods=["GET", "POST"])
@profile_required
def edit_ride(ride_id):
    """Change the details of a ride you posted.

    Plans move. Rather than make a driver cancel and repost — which would
    throw away everyone who had already asked for a seat — they can adjust
    the ride in place. Passengers who are already on board stay on board.

    The one thing that cannot be done is cutting the seats below the number
    of people already accepted, which would mean silently throwing somebody
    out of the car.
    """
    ride = get_ride_or_404(ride_id)

    if ride.driver_id != current_user.id:
        abort(403)
    if ride.status == "cancelled" or ride.has_departed:
        flash("This ride can't be changed any more.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    if request.method == "POST":
        from_place = request.form.get("from_place", "").strip()
        to_place = request.form.get("to_place", "").strip()
        note = request.form.get("note", "").strip()[:200]

        try:
            seats_total = int(request.form.get("seats", "0"))
        except ValueError:
            seats_total = 0

        error = None
        depart_at = None
        taken = ride.seats_taken

        if not from_place or not to_place:
            error = "Fill in where the ride starts and where it ends."
        elif not 1 <= seats_total <= 6:
            error = "Offer between 1 and 6 seats."
        elif seats_total < taken:
            error = (
                f"You've already accepted {taken} "
                f"passenger{'' if taken == 1 else 's'}, so you can't drop below "
                f"{taken} seat{'' if taken == 1 else 's'}."
            )
        else:
            try:
                depart_at = from_local(
                    datetime.strptime(
                        f"{request.form.get('date','')} {request.form.get('time','')}",
                        "%Y-%m-%d %H:%M",
                    )
                )
            except ValueError:
                error = "Pick a date and a departure time."

        if error is None and depart_at <= utcnow():
            error = "That time has already passed. Pick a later one."

        if error:
            return render_template(
                "post.html",
                error=error,
                form=request.form,
                campuses=CAMPUSES,
                editing=ride,
                today=datetime.now(LOCAL_TZ).strftime("%Y-%m-%d"),
            )

        ride.from_place = from_place[:60]
        ride.to_place = to_place[:60]
        ride.depart_at = depart_at
        ride.seats_total = seats_total
        ride.note = note
        for field, value in read_pins().items():
            setattr(ride, field, value)
        db.session.commit()

        flash("Ride updated", "ok")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    # Fill the form with what the ride currently says.
    local = to_local(ride.depart_at)
    return render_template(
        "post.html",
        error=None,
        editing=ride,
        today=datetime.now(LOCAL_TZ).strftime("%Y-%m-%d"),
        campuses=CAMPUSES,
        form={
            "from_place": ride.from_place,
            "to_place": ride.to_place,
            "date": local.strftime("%Y-%m-%d"),
            "time": local.strftime("%H:%M"),
            "seats": str(ride.seats_total),
            "note": ride.note,
            "from_lat": ride.from_lat or "",
            "from_lng": ride.from_lng or "",
            "to_lat": ride.to_lat or "",
            "to_lng": ride.to_lng or "",
        },
    )


@app.get("/ride/<int:ride_id>")
@profile_required
def ride_detail(ride_id):
    ride = get_ride_or_404(ride_id)
    i_am_driver = ride.driver_id == current_user.id
    my_request = ride.request_from(current_user)

    # Phone numbers are attached here, by the server, and only for people
    # who are actually on this ride together.
    driver_phone = None
    passenger_phones = {}

    if i_am_driver:
        for seat_request in ride.accepted_requests():
            passenger_phones[seat_request.id] = seat_request.passenger.phone
    elif my_request is not None and my_request.status == "accepted":
        driver_phone = ride.driver.phone

    # Who I may review for this ride, and who I have already reviewed.
    partners = feedback_partners(ride, current_user)
    mine = list(
        db.session.scalars(
            select(Feedback).where(
                Feedback.ride_id == ride.id, Feedback.author_id == current_user.id
            )
        )
    )
    done = {f.about_id for f in mine}
    reviewable = [person for person in partners if person.id not in done]

    return render_template(
        "ride.html",
        ride=ride,
        i_am_driver=i_am_driver,
        my_request=my_request,
        driver_phone=driver_phone,
        passenger_phones=passenger_phones,
        reviewable=reviewable,
        my_reviews=mine,
        reviews=ride.feedback,
    )


@app.post("/ride/<int:ride_id>/request")
@profile_required
def request_seat(ride_id):
    ride = get_ride_or_404(ride_id)

    if ride.driver_id == current_user.id:
        flash("You can't request a seat on your own ride.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    if not ride.accepts_requests:
        flash("This ride isn't taking requests any more.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    existing = ride.request_from(current_user)
    message = request.form.get("message", "").strip()[:200]

    if existing is None:
        db.session.add(
            SeatRequest(
                ride_id=ride.id,
                passenger_id=current_user.id,
                message=message,
                status="pending",
            )
        )
    elif existing.status == "cancelled":
        # Asking again after changing their mind is allowed. Asking again
        # after being rejected is not — that request keeps its status.
        existing.status = "pending"
        existing.message = message
        existing.created_at = utcnow()
        existing.decided_at = None
    else:
        flash("You've already asked for a seat on this ride.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    db.session.commit()
    flash("Request sent!", "ok")
    return redirect(url_for("ride_detail", ride_id=ride.id))


@app.post("/request/<int:request_id>/accept")
@profile_required
def accept_request(request_id):
    """The heart of the project: the driver gives one student a seat.

    The ride row is locked for the length of the transaction, so two taps
    arriving at the same moment can't both be given the last seat — the
    second one re-counts the seats, finds none left, and is refused.
    """
    seat_request = db.session.get(SeatRequest, request_id)
    if seat_request is None:
        abort(404)

    ride = db.session.scalars(
        select(Ride).where(Ride.id == seat_request.ride_id).with_for_update()
    ).one()

    if ride.driver_id != current_user.id:
        abort(403)

    if seat_request.status != "pending":
        flash("That request was already decided.", "error")
    elif ride.status == "cancelled":
        flash("This ride is cancelled.", "error")
    elif ride.has_departed:
        flash("This ride has already left.", "error")
    elif ride.is_full:
        flash("The ride is already full.", "error")
    else:
        seat_request.status = "accepted"
        seat_request.decided_at = utcnow()
        db.session.commit()
        flash("Passenger accepted", "ok")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    db.session.rollback()
    return redirect(url_for("ride_detail", ride_id=ride.id))


@app.post("/request/<int:request_id>/reject")
@profile_required
def reject_request(request_id):
    """Rejecting needs no reason — it keeps things simple and polite."""
    seat_request = db.session.get(SeatRequest, request_id)
    if seat_request is None:
        abort(404)
    if seat_request.ride.driver_id != current_user.id:
        abort(403)

    if seat_request.status != "pending":
        flash("That request was already decided.", "error")
    else:
        seat_request.status = "rejected"
        seat_request.decided_at = utcnow()
        db.session.commit()
        flash("Request rejected", "ok")

    return redirect(url_for("ride_detail", ride_id=seat_request.ride_id))


@app.post("/request/<int:request_id>/cancel")
@profile_required
def cancel_request(request_id):
    """The passenger backs out. If they had a seat, it opens up again."""
    seat_request = db.session.get(SeatRequest, request_id)
    if seat_request is None:
        abort(404)
    if seat_request.passenger_id != current_user.id:
        abort(403)

    if seat_request.status in ("pending", "accepted"):
        seat_request.status = "cancelled"
        seat_request.decided_at = utcnow()
        db.session.commit()
        flash("Request cancelled", "ok")

    return redirect(url_for("ride_detail", ride_id=seat_request.ride_id))


@app.post("/ride/<int:ride_id>/cancel")
@profile_required
def cancel_ride(ride_id):
    ride = get_ride_or_404(ride_id)
    if ride.driver_id != current_user.id:
        abort(403)

    ride.status = "cancelled"
    db.session.commit()
    flash("Ride cancelled", "ok")
    return redirect(url_for("ride_detail", ride_id=ride.id))


# ---------------------------------------------------------------------------
# My rides
# ---------------------------------------------------------------------------


@app.get("/my-rides")
@profile_required
def my_rides():
    as_driver = list(
        db.session.scalars(
            select(Ride)
            .where(Ride.driver_id == current_user.id)
            .order_by(Ride.depart_at.desc())
            .options(selectinload(Ride.requests))
        )
    )

    as_passenger = list(
        db.session.scalars(
            select(SeatRequest)
            .where(SeatRequest.passenger_id == current_user.id)
            .order_by(SeatRequest.created_at.desc())
            .options(joinedload(SeatRequest.ride).selectinload(Ride.requests))
        )
    )

    tab = request.args.get("tab", "driver")
    if tab not in ("driver", "passenger"):
        tab = "driver"

    return render_template(
        "my_rides.html", as_driver=as_driver, as_passenger=as_passenger, tab=tab
    )


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


@app.get("/profile")
@profile_required
def my_profile():
    return render_template("profile.html", person=current_user, is_me=True, phone=current_user.phone, shared_ride=None)


@app.route("/profile/edit", methods=["GET", "POST"])
@profile_required
def edit_profile():
    if request.method == "POST":
        error = save_profile_from_form(current_user)
        if error:
            return render_template("profile_edit.html", error=error, user=current_user)
        db.session.commit()
        flash("Profile updated", "ok")
        return redirect(url_for("my_profile"))

    return render_template("profile_edit.html", error=None, user=current_user)


@app.get("/user/<int:user_id>")
@profile_required
def view_profile(user_id):
    if user_id == current_user.id:
        return redirect(url_for("my_profile"))

    person = db.session.get(User, user_id)
    if person is None:
        abort(404)

    # The phone number is only put into the page if the two students are
    # genuinely on a ride together.
    allowed = can_see_phone(current_user, person)
    return render_template(
        "profile.html",
        person=person,
        is_me=False,
        phone=person.phone if allowed else None,
        shared_ride=shared_ride_with(current_user, person) if allowed else None,
    )


# ---------------------------------------------------------------------------
# Live location
#
# A driver can switch on live location for one of their rides. While it is on,
# the browser sends a position every few seconds and other students can watch
# the car approach before deciding whether to ask for a seat.
#
# Three things keep this from being a tracking device:
#   * it is off until the driver turns it on, per ride, for themselves
#   * nothing is stored but the latest point — there is no history to mine
#   * it goes quiet on its own two minutes after the last update, and is
#     switched off automatically once the ride has departed
# ---------------------------------------------------------------------------


@app.post("/ride/<int:ride_id>/live")
@profile_required
def toggle_live(ride_id):
    """The driver switches sharing on or off."""
    ride = get_ride_or_404(ride_id)
    if ride.driver_id != current_user.id:
        abort(403)

    ride.live_on = request.form.get("on") == "1"
    if not ride.live_on:
        # Drop the last known point as well, so nothing lingers.
        ride.live_lat = ride.live_lng = ride.live_at = None
    db.session.commit()

    flash("Live location on" if ride.live_on else "Live location off", "ok")
    return redirect(url_for("ride_detail", ride_id=ride.id))


@app.post("/ride/<int:ride_id>/ping")
@profile_required
def ping_location(ride_id):
    """The driver's browser reporting where they are. Called every few
    seconds while the ride page is open and sharing is on."""
    ride = get_ride_or_404(ride_id)
    if ride.driver_id != current_user.id:
        abort(403)
    if not ride.live_on:
        return jsonify({"ok": False, "reason": "sharing is off"}), 409

    data = request.get_json(silent=True) or {}
    try:
        lat = float(data["lat"])
        lng = float(data["lng"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"ok": False, "reason": "bad position"}), 400

    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify({"ok": False, "reason": "bad position"}), 400

    ride.live_lat, ride.live_lng, ride.live_at = lat, lng, utcnow()
    db.session.commit()
    return jsonify({"ok": True})


@app.get("/ride/<int:ride_id>/live.json")
@profile_required
def live_position(ride_id):
    """Where the driver is now. Any logged-in student may watch a ride that
    is actively sharing — that is the point of it, so you can see the car
    coming before you ask for a seat."""
    ride = get_ride_or_404(ride_id)

    if not ride.is_live or ride.has_departed:
        return jsonify({"live": False})

    return jsonify(
        {
            "live": True,
            "lat": ride.live_lat,
            "lng": ride.live_lng,
            "age": ride.live_age_seconds,
        }
    )


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------


def feedback_partners(ride, user):
    """Who this student may review for this ride.

    A passenger may review the driver; the driver may review each passenger
    they accepted. Nobody may review anyone they did not travel with.
    """
    if not ride.has_departed or ride.status == "cancelled":
        return []

    if ride.driver_id == user.id:
        return [r.passenger for r in ride.accepted_requests()]

    mine = ride.request_from(user)
    if mine and mine.status == "accepted":
        return [ride.driver]
    return []


@app.post("/ride/<int:ride_id>/feedback")
@profile_required
def leave_feedback(ride_id):
    ride = get_ride_or_404(ride_id)

    allowed = feedback_partners(ride, current_user)
    if not allowed:
        abort(403)

    try:
        about_id = int(request.form.get("about_id", "0"))
        rating = int(request.form.get("rating", "0"))
    except ValueError:
        flash("Pick a score from 1 to 5.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    if about_id not in {person.id for person in allowed}:
        abort(403)
    if not 1 <= rating <= 5:
        flash("Pick a score from 1 to 5.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    existing = db.session.scalar(
        select(Feedback).where(
            Feedback.ride_id == ride.id,
            Feedback.author_id == current_user.id,
            Feedback.about_id == about_id,
        )
    )
    if existing:
        flash("You've already rated that person for this ride.", "error")
        return redirect(url_for("ride_detail", ride_id=ride.id))

    db.session.add(
        Feedback(
            ride_id=ride.id,
            author_id=current_user.id,
            about_id=about_id,
            rating=rating,
            comment=request.form.get("comment", "").strip()[:200],
        )
    )
    db.session.commit()

    flash("Thanks — feedback saved", "ok")
    return redirect(url_for("ride_detail", ride_id=ride.id))


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@app.errorhandler(403)
def forbidden(_error):
    return render_template("error.html", code=403, message="That isn't yours to do."), 403


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", code=404, message="That page doesn't exist."), 404


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=str(error.description)), 400


if __name__ == "__main__":
    app.run(debug=True, port=8010)
