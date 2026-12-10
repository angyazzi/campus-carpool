"""
Set a student's password from the command line.

Useful when an account was made with an address that cannot receive mail,
which is the case for every demonstration account. The emailed reset link
only works if the inbox is real; this does not need one.

    python reset_password.py someone@net.usek.edu.lb newpassword

Point it at the deployed database by passing DATABASE_URL, exactly as with
seed.py:

    DATABASE_URL="postgresql://…" python reset_password.py a@b.lb newpass

It needs access to the database, so it is not a way around the login. It is
the same power a database administrator already has.
"""

import sys

from app import app
from models import User, db


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        print("\nAccounts in this database:")
        with app.app_context():
            for person in db.session.query(User).order_by(User.id):
                print(f"  {person.id:>3}  {person.email:<38} {person.full_name}")
        sys.exit(1)

    email, password = sys.argv[1].strip().lower(), sys.argv[2]

    if len(password) < 6:
        sys.exit("The password needs at least 6 characters.")

    with app.app_context():
        person = db.session.query(User).filter_by(email=email).first()
        if person is None:
            sys.exit(f"No account uses {email}. Run with no arguments to list them.")

        person.set_password(password)
        db.session.commit()
        print(f"Password set for {person.full_name} <{person.email}>.")


if __name__ == "__main__":
    main()
