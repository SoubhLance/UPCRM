import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import dry_run, env, test_emails

logger = logging.getLogger(__name__)


def send_email(receiver: str, subject: str, body: str) -> bool:
    """
    Sends an email using SMTP_SSL. Returns True only when it was really sent.

    Two safety checks come first:
    1. The receiver must be in TEST_EMAILS.
    2. DRY_RUN must be "false". It is true by default.

    Logs never contain the address, the subject or the body.
    """
    if receiver.strip().lower() not in test_emails():
        logger.warning("Email refused: the address is not in TEST_EMAILS")
        return False

    if dry_run():
        logger.info("DRY_RUN is on: email not sent")
        return False

    sender = env("SMTP_EMAIL")
    password = env("SMTP_PASSWORD")
    if not sender or not password:
        logger.error("Email not sent: SMTP_EMAIL or SMTP_PASSWORD is missing in .env")
        return False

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
        return False
    logger.info("Email sent")
    return True
