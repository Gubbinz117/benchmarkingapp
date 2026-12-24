"""Send emails and ntfy notices from the job runner, so pages never wait for them.

Emails go through any SMTP service set by EMAIL_* variables; links in them use APP_URL. ntfy
notices go to NTFY_URL. Notices never contain personal data: no names, emails or notes.
Sent messages are deleted straight away; ones that keep failing are dropped after a day.
"""

import logging
import os
import sys
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.mail.backends.base import BaseEmailBackend
from django.utils import timezone

from .models import Outbox, User

logger = logging.getLogger(__name__)
WAITS = [1, 5, 15, 60, 240, 720]  # minutes before each retry
SUBJECT = "Benchmarking App: "


def email_on() -> bool:
    return settings.EMAIL_ENABLED


def queue_email(to: str, subject: str, body: str) -> None:
    if email_on() and to:
        Outbox.objects.create(kind=Outbox.Kind.EMAIL, to=to, subject=SUBJECT + subject, body=body)


def callers(depth: int = 3) -> str:
    """Where a notice was asked for: the last few steps, newest first."""
    found, frame = [], sys._getframe(2)
    while frame and len(found) < depth:
        found.append(f"{frame.f_code.co_filename.rsplit('/', 1)[-1]}:{frame.f_lineno}"
                     f" {frame.f_code.co_name}")  # fmt: skip
        frame = frame.f_back
    return " < ".join(found)


def link(path: str) -> str:
    """A full link for an email. Always from APP_URL, never the address a visit came from."""
    return settings.APP_URL.rstrip("/") + path


def notify(title: str, message: str, admins_by_email: bool = False) -> None:
    """Tell administrators, by ntfy and, if asked, email. Never put personal data in these."""
    if settings.NTFY_URL:
        waiting = Outbox.objects.filter(kind=Outbox.Kind.NTFY, subject=title, body=message)
        if waiting.exists():  # the same notice is waiting to go: once is enough
            logger.info("Notice %r is waiting already, so not queued again", title)
        else:
            item = Outbox.objects.create(kind=Outbox.Kind.NTFY, subject=title, body=message)
            # Titles never hold personal data, so they can be logged: where each notice came from.
            logger.info("Notice %s queued: %r (from %s, process %s)", item.pk, title, callers(),
                        os.getpid())  # fmt: skip
    if admins_by_email:
        for address in User.objects.filter(is_staff=True, is_active=True).exclude(email=""):
            queue_email(address.email, title, f"{message}\n\n{link('/people/')}")


class OutboxBackend(BaseEmailBackend):
    """Django's mail backend for the app: emails (such as allauth's) join the outbox."""

    def send_messages(self, messages):
        for message in messages:
            for to in message.to:
                Outbox.objects.create(
                    kind=Outbox.Kind.EMAIL,
                    to=to,
                    subject=str(message.subject)[:200],
                    body=str(message.body),
                )
        return len(messages)


def smtp():
    return get_connection(
        "django.core.mail.backends.smtp.EmailBackend",
        host=settings.EMAIL_HOST,
        port=settings.EMAIL_PORT,
        username=settings.EMAIL_HOST_USER,
        password=settings.EMAIL_HOST_PASSWORD,
        use_tls=settings.EMAIL_SECURITY == "starttls",
        use_ssl=settings.EMAIL_SECURITY == "ssl",
        timeout=20,
    )


def send_ntfy(item: Outbox) -> None:
    request = urllib.request.Request(  # noqa: S310 (an https address set by the administrator)
        settings.NTFY_URL,
        data=item.body.encode(),
        headers={"Title": item.subject.encode("ascii", "replace").decode(), "Tags": "bar_chart"},
        method="POST",
    )
    if settings.NTFY_TOKEN:
        request.add_header("Authorization", f"Bearer {settings.NTFY_TOKEN}")
    with urllib.request.urlopen(request, timeout=20) as answer:  # noqa: S310
        answer.read(1000)


def why_unsent(error: BaseException) -> str:
    """Why sending failed, for the log, without the address it was for: a mail server's code
    and words (its refusals list addresses, so those are left out), or the network's reason."""
    import smtplib

    if isinstance(error, (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused)):
        return f"{type(error).__name__} (the mail server refused an address)"
    if isinstance(error, smtplib.SMTPResponseException):
        message = error.smtp_error
        message = message.decode(errors="replace") if isinstance(message, bytes) else message
        return f"{type(error).__name__}: {error.smtp_code} {message}"[:300]
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code} {error.reason}"  # never the address: it holds the topic
    if isinstance(error, urllib.error.URLError):
        return f"URLError: {error.reason}"[:300]
    return f"{type(error).__name__}: {error}"[:300]


def send_waiting(limit: int = 20) -> int:
    """Send what's due. Returns how many were sent."""
    now = timezone.now()
    Outbox.objects.filter(created_at__lt=now - timedelta(days=1)).delete()
    # Notices queued more than once (before they were merged) go once: the oldest stays.
    seen = set()
    for pk, subject, body in (
        Outbox.objects.filter(kind=Outbox.Kind.NTFY)
        .order_by("id")
        .values_list("id", "subject", "body")
    ):
        if (subject, body) in seen:
            Outbox.objects.filter(pk=pk).delete()
        seen.add((subject, body))
    due = list(Outbox.objects.filter(next_try__lte=now)[:limit])
    if due:
        logger.info(
            "Sending %s of %s waiting (process %s)",
            len(due),
            Outbox.objects.count(),
            os.getpid(),
        )
    sent = 0
    for item in due:
        try:
            if item.kind == Outbox.Kind.EMAIL:
                if not email_on():
                    item.delete()
                    continue
                with smtp() as connection:
                    EmailMessage(
                        item.subject,
                        item.body,
                        settings.EMAIL_FROM,
                        [item.to],
                        connection=connection,
                    ).send()
            else:
                if not settings.NTFY_URL:
                    item.delete()
                    continue
                send_ntfy(item)
        except Exception as error:  # noqa: BLE001 (any failure means: try again later)
            item.attempts += 1
            # Never log the address: it's personal data.
            logger.warning(
                "Couldn't send %s %s (try %s of %s): %s",
                item.kind,
                item.pk,
                item.attempts,
                len(WAITS) + 1,
                why_unsent(error),
            )
            if item.attempts > len(WAITS):
                logger.error("Gave up on %s %s after %s tries", item.kind, item.pk, item.attempts)
                item.delete()
                continue
            item.error = why_unsent(error)
            item.next_try = now + timedelta(minutes=WAITS[item.attempts - 1])
            item.save()
            continue
        if item.kind == Outbox.Kind.NTFY:
            logger.info(
                "Notice %s sent: %r (queued %s, try %s)",
                item.pk,
                item.subject,
                item.created_at.isoformat(timespec="seconds"),
                item.attempts + 1,
            )
        item.delete()
        sent += 1
    return sent
