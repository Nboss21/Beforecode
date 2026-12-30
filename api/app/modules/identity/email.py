import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("beforecode.email")


def send_email(to_email: str, subject: str, body: str) -> bool:
    """Send a plain-text email via SMTP (STARTTLS or plain Mailpit).

    Returns True when delivered, False when unconfigured or delivery fails.
    Never logs credentials, recipients, tokens, or message bodies.
    """
    if not settings.smtp_host:
        logger.debug("SMTP host not configured; skipping email delivery")
        return False

    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as client:
            if settings.smtp_starttls:
                client.ehlo()
                client.starttls()
                client.ehlo()
            if settings.smtp_user and settings.smtp_password:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        logger.warning("Email delivery failed via SMTP")
        return False


def send_verification_email(to_email: str, verify_url: str) -> bool:
    """Send the single-use email verification link."""
    subject = "Verify your BeforeCode email address"
    body = (
        "Welcome to BeforeCode.\n\n"
        "Please verify your email address by opening the link below "
        "(valid for 24 hours, single use):\n\n"
        f"{verify_url}\n\n"
        "If you did not create an account, you can ignore this message.\n"
    )
    return send_email(to_email, subject, body)


def send_lockout_email(to_email: str, lock_minutes: int = 15) -> bool:
    """Notify the user after consecutive failed login attempts lock their account."""
    subject = "BeforeCode account temporarily locked"
    body = (
        "Your BeforeCode account has been temporarily locked for "
        f"{lock_minutes} minutes after 5 consecutive failed sign-in attempts.\n\n"
        "If this was not you, consider changing your password once the lock expires.\n"
    )
    return send_email(to_email, subject, body)
