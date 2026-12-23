"""
Find out why the mail login fails. Sends no email and never prints the address or password.

Run from any folder:  python backend/check_smtp.py
"""
import re
import smtplib
import ssl

from config import env


def reply(code, text) -> str:
    """The server's code, such as "535 5.7.8". The rest of the text is left out."""
    detail = re.search(rb"\d\.\d+\.\d+", text if isinstance(text, bytes) else str(text).encode())
    return f"{code} {detail.group().decode() if detail else ''}".strip()


def check_settings(host: str, email: str, password: str) -> None:
    plain = password.replace(" ", "")
    print("Settings (yes/no only)")
    print("  server is smtp.gmail.com:       ", "yes" if host == "smtp.gmail.com" else "NO")
    print("  email is filled in:             ", "yes" if "@" in email and "example.com" not in email else "NO")
    print("  password is filled in:          ", "yes" if password and not password.startswith("your_") else "NO")
    print("  looks like an app password (16):", "yes" if re.fullmatch(r"[a-z]{16}", plain) else "NO")
    print("  password has no spaces:         ", "yes" if plain == password else "NO")


def try_login(host: str, port: int, email: str, password: str) -> bool:
    print(f"\nPort {port}")
    step = "connect"
    server = None
    try:
        context = ssl.create_default_context()
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=15)
            step = "encrypt"
            server.starttls(context=context)
        print("  connect: ok")
        step = "hello"
        print("  hello:  ", reply(*server.ehlo()))
        step = "login"
        # One method only, so the first answer is not hidden by a second try
        server.user, server.password = email, password
        print("  login:  ", reply(*server.auth("PLAIN", server.auth_plain)), "- it works")
        return True
    except smtplib.SMTPAuthenticationError as error:
        print("  login:   refused,", reply(error.smtp_code, error.smtp_error))
    except Exception as error:
        print(f"  {step}: stopped, {type(error).__name__}")
    finally:
        if server:
            server.close()
    return False


def main():
    host, email, password = env("SMTP_SERVER", "smtp.gmail.com"), env("SMTP_EMAIL"), env("SMTP_PASSWORD")
    check_settings(host, email, password)
    for port in (465, 587):
        try_login(host, port, email, password)
    print("\nNo email was sent.")


if __name__ == "__main__":
    main()
