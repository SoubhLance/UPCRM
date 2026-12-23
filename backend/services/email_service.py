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
    "sent", "refused", "dry_run", "failed" or "unknown". The reason never has the address.

    "unknown" means the email may have gone out: the connection broke during sendmail().
    Callers must not send it again. Old callers get False for it.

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

    # SMTP errors can contain the address, so only the error type is logged
    server_name = env("SMTP_SERVER", "smtp.gmail.com")
    try:
        server = smtplib.SMTP_SSL(server_name, int(env("SMTP_PORT", "465")), timeout=10.0)
    except Exception as error:
        logger.error("Email not sent, could not connect: %s", type(error).__name__)
        return result("failed", f"could not connect: {type(error).__name__}")

    try:
        try:
            server.login(sender, password)
        except Exception as error:  # nothing was sent yet
            logger.error("Email not sent, login failed: %s", type(error).__name__)
            return result("failed", f"login failed: {type(error).__name__}")

        try:
            server.sendmail(sender, receiver.strip(), msg.as_string())
        except (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError) as error:
            # The server said no to the sender, the receiver or the content: nothing was delivered
            logger.error("Email not sent, the mail server refused it: %s", type(error).__name__)
            return result("failed", f"the mail server refused it: {type(error).__name__}")
        except Exception as error:
            # The connection broke while sending. The email may have been delivered.
            logger.error("Email may or may not be sent: %s", type(error).__name__)
            return result("unknown", f"connection broke while sending: {type(error).__name__}")
    finally:
        _close(server)
    logger.info("Email sent")
    return result("sent")


def _close(server) -> None:
    """Close the connection. An error here does not change the result: the email is already handed over."""
    try:
        server.quit()
    except Exception as error:
        logger.warning("Error while closing the mail connection: %s", type(error).__name__)
        try:
            server.close()
        except Exception:
            pass
