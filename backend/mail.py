"""Outgoing e-mail: invitations and password resets.

Backends: "smtp" sends through the configured server (STARTTLS required),
"console" prints the message (local development), "memory" keeps it in a list
(tests). Messages are sent after the HTTP response (FastAPI background task),
so the response time does not reveal whether an address exists.
"""

import datetime as dt
import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from .config import Settings

log = logging.getLogger("psikopedi.mail")


ISTANBUL = ZoneInfo("Europe/Istanbul")


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


class Mailer:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.outbox: list[Mail] = []  # memory backend only

    def send(self, mail: Mail) -> None:
        backend = self.settings.mail_backend
        if backend == "memory":
            self.outbox.append(mail)
        elif backend == "console":
            # Printed, not logged: the log redacts the link's token (logs.py), and local
            # development needs it. Deployed environments must use SMTP (config.py).
            print(
                f"E-mail (console backend, not sent)\nTo: {mail.to}\nSubject: {mail.subject}\n\n{mail.body}", flush=True
            )
        else:
            self._send_smtp(mail)

    def _send_smtp(self, mail: Mail) -> None:
        s = self.settings
        msg = EmailMessage()
        msg["From"] = s.mail_from
        msg["To"] = mail.to
        msg["Subject"] = mail.subject
        msg.set_content(mail.body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if s.smtp_username:
                    smtp.login(s.smtp_username, s.smtp_password)
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException):
            # Logged without the body: it contains a single-use link.
            log.exception("Sending e-mail %r failed", mail.subject)


def invite_mail(settings: Settings, to: str, display_name: str, inviter: str, token: str) -> Mail:
    # The token goes in the URL fragment, which browsers never send to a server,
    # so it cannot end up in access logs or Referer headers.
    link = f"{settings.public_base_url}/panel/davet#{token}"
    return Mail(
        to=to,
        subject="Psikopedi ekibine davet edildin",
        body=(
            f"Merhaba {display_name},\n\n"
            f"{inviter} seni Psikopedi'nin yönetim paneline davet etti. Hesabını açmak için "
            f"aşağıdaki bağlantıya tıkla ve bir parola belirle:\n\n{link}\n\n"
            "Bağlantı 48 saat geçerlidir ve bir kez kullanılabilir. Hesabını açarken iki aşamalı "
            "doğrulamayı da kuracaksın; telefonunda bir doğrulama uygulaması (Google Authenticator, "
            "Microsoft Authenticator, 1Password vb.) hazır olsun.\n\n"
            "Bu daveti beklemiyorsan bu e-postayı yok sayabilirsin.\n"
        ),
    )


# What changed, for the notice sent after every change to how an account signs in (ASVS 2.2.3, 2.5.5).
SECURITY_NOTICES = {
    "password.changed": "Parolan değiştirildi.",
    "password.reset": "Parolan, e-postayla gönderilen sıfırlama bağlantısıyla değiştirildi.",
    "2fa.enabled": "Hesabına iki aşamalı doğrulama kuruldu.",
    "2fa.recovery_codes_regenerated": "Kurtarma kodların yenilendi; eski kodlar artık çalışmıyor.",
    "2fa.reset": "Bir yönetici iki aşamalı doğrulamanı sıfırladı; bir sonraki girişte yeniden kuracaksın.",
}


def security_notice_mail(settings: Settings, to: str, display_name: str, event: str) -> Mail:
    """Tells the account owner what changed, so a change they did not make does not go unnoticed."""
    when = dt.datetime.now(ISTANBUL).strftime("%d.%m.%Y %H:%M")
    return Mail(
        to=to,
        subject="Psikopedi hesabında güvenlik değişikliği",
        body=(
            f"Merhaba {display_name},\n\n"
            f"{SECURITY_NOTICES[event]} ({when}, Türkiye saati)\n\n"
            "Bunu sen yaptıysan bir şey yapmana gerek yok.\n\n"
            "Sen yapmadıysan hemen parolanı sıfırla ve ekibin yöneticisine haber ver:\n"
            f"{settings.public_base_url}/panel/sifremi-unuttum\n"
        ),
    )


def reset_mail(settings: Settings, to: str, display_name: str, token: str) -> Mail:
    link = f"{settings.public_base_url}/panel/sifre-sifirla#{token}"
    return Mail(
        to=to,
        subject="Psikopedi parola sıfırlama",
        body=(
            f"Merhaba {display_name},\n\n"
            f"Parolanı sıfırlamak için bu bağlantıyı kullan:\n\n{link}\n\n"
            "Bağlantı 30 dakika geçerlidir ve bir kez kullanılabilir. Parolan değişince tüm "
            "cihazlardaki oturumların kapanır.\n\n"
            "Bu isteği sen yapmadıysan bu e-postayı yok sayabilirsin; parolan değişmez.\n"
        ),
    )
