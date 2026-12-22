"""Make a password hash for backend/.env. Run: python hash_password.py"""
import getpass
import sys

from services.auth_service import hash_password


def main():
    password = getpass.getpass("New password (hidden while you type): ")
    if password != getpass.getpass("Type it again: "):
        sys.exit("The passwords do not match.")
    if len(password) < 8:
        sys.exit("Use at least 8 characters.")
    try:
        hashed = hash_password(password)
    except ValueError as error:
        sys.exit(str(error))
    print("Put this in backend/.env, with the single quotes:")
    print(f"'{hashed}'")


if __name__ == "__main__":
    main()
