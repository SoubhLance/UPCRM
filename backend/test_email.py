"""Try the email settings by hand. Run: python test_email.py
Sends to the first address in TEST_EMAILS, and only if DRY_RUN=false."""
import sys

from config import env_list
from services.email_service import send_email

if __name__ == "__main__":
    receivers = env_list("TEST_EMAILS")
    if not receivers:
        sys.exit("Add your own address to TEST_EMAILS in backend/.env first.")
    if send_email(receivers[0], "UPCRM Test Email", "SMTP integration successful."):
        print("Email sent.")
    else:
        print("No email was sent. If DRY_RUN is true, this is correct.")
