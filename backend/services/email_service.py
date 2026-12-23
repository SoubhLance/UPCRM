import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import dry_run, env, test_emails

logger = logging.getLogger(__name__)


def send_email(receiver: str, subject: str, body: str, *, with_reason: bool = False):
    """
    Sends an email using SMTP_SSL. Returns True only when it was really sent.
    With with_reason=True it returns (status, reason) instead, where status is
    "sent", "refused", "dry_run" or "failed". The reason never has the address.

    Two safety checks come first:
    1. The receiver must be in TEST_EMAILS.
    2. DRY_RUN must be "false". It is true by default.

    Logs never contain the address, the subject or the body.
    """

    def result(status: str, reason: str = ""):
        return (status, reason) if with_reason else status == "sent"

    if receiver.strip().lower() not in test_emails():
        logger.warning("Email refused: the address is not in TEST_EMAILS")
        return result("refused", "the address is not in TEST_EMAILS")

    if dry_run():
        logger.info("DRY_RUN is on: email not sent")
        return result("dry_run", "DRY_RUN is on")

    sender = env("SMTP_EMAIL")
    password = env("SMTP_PASSWORD")
    if not sender or not password:
        logger.error("Email not sent: SMTP_EMAIL or SMTP_PASSWORD is missing in .env")
        return result("failed", "SMTP_EMAIL or SMTP_PASSWORD is missing")

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = receiver.strip()
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        server_name = env("SMTP_SERVER", "smtp.gmail.com")
        with smtplib.SMTP_SSL(server_name, int(env("SMTP_PORT", "465")), timeout=10.0) as server:
            server.login(sender, password)
            server.sendmail(sender, receiver.strip(), msg.as_string())
    except Exception as error:
        # SMTP errors can contain the address, so only the error type is logged
        logger.error("Email not sent: %s", type(error).__name__)
        return result("failed", f"mail server error: {type(error).__name__}")
    logger.info("Email sent")
    return result("sent")
