"""Safely reset an existing Attendrix Admin password from a trusted shell."""

import argparse
from getpass import getpass

from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import Role, User


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset an existing Attendrix Admin password.")
    parser.add_argument("--login", required=True, help="Admin login ID to reset")
    args = parser.parse_args()

    confirmation = input(f"Type the Admin login ID '{args.login}' to confirm: ").strip()
    if confirmation != args.login:
        raise SystemExit("Login ID did not match; password was not changed.")

    password = getpass("New password (minimum 14 characters): ")
    repeated = getpass("Repeat new password: ")
    if password != repeated:
        raise SystemExit("Passwords did not match; password was not changed.")
    if len(password) < 14:
        raise SystemExit("Password must be at least 14 characters; password was not changed.")

    db: Session = SessionLocal()
    try:
        user = db.query(User).filter(User.login_id == args.login).one_or_none()
        if user is None or user.role != Role.ADMIN:
            raise SystemExit("No Admin account matched that login ID; password was not changed.")
        user.password_hash = PasswordHash.recommended().hash(password)
        db.commit()
        print("Admin password updated successfully.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
