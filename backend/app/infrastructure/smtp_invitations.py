import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit

from app.core.config import Settings
from app.application.invitations import InvitationDeliveryError


class SmtpInvitationDelivery:
    def __init__(self, settings: Settings):
        self.settings = settings

    def validate_configuration(self) -> None:
        settings = self.settings
        try:
            url = urlsplit(settings.INVITATION_WEB_URL)
            port = url.port
            hostname = url.hostname
        except ValueError as exc:
            raise InvitationDeliveryError("Invalid invitation URL") from exc
        if (
            not settings.SMTP_FROM or not hostname
            or url.username or url.password or url.query or url.fragment
            or url.path not in ("", "/") or (port is not None and port < 1)
        ):
            raise InvitationDeliveryError("Invitation email is not configured securely")
        if settings.INVITATION_DELIVERY_MODE == "local":
            if (
                settings.SMTP_HOST != "mailpit" or settings.SMTP_PORT != 1025
                or url.scheme != "http" or hostname not in ("localhost", "127.0.0.1", "::1")
            ):
                raise InvitationDeliveryError("Local invitation delivery requires the local Mailpit service")
        elif (
            not settings.SMTP_HOST or not settings.SMTP_USERNAME
            or not settings.SMTP_PASSWORD.get_secret_value()
            or (url.scheme != "https" and not (
                url.scheme == "http" and hostname in ("localhost", "127.0.0.1", "::1")
            ))
        ):
            raise InvitationDeliveryError("Invitation email is not configured securely")

    def _send(self, email: str, token: str) -> None:
        self.validate_configuration()
        settings = self.settings
        base_url = settings.INVITATION_WEB_URL.rstrip("/")
        message = EmailMessage()
        try:
            message["From"] = settings.SMTP_FROM
            message["To"] = email
            message["Subject"] = "Invitación a AI Delivery Control Plane"
            message.set_content(
                "Has recibido una invitación para activar tu cuenta.\n\n"
                f"Abre el siguiente enlace y confirma tu correo: {base_url}/activate#token={token}\n\n"
                f"También puedes introducir este código en la aplicación: {token}\n\n"
                "El enlace solo se puede usar una vez y caduca en 30 minutos. "
                "Si no esperabas esta invitación, ignora este mensaje."
            )
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
                if settings.INVITATION_DELIVERY_MODE == "smtp":
                    smtp.ehlo()
                    smtp.starttls(context=ssl.create_default_context())
                    smtp.ehlo()
                    smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD.get_secret_value())
                refused = smtp.send_message(message)
                if refused:
                    raise InvitationDeliveryError("Invitation was not accepted")
        except (smtplib.SMTPException, OSError, ValueError) as exc:
            raise InvitationDeliveryError("Invitation delivery failed") from exc

    async def send(self, email: str, token: str) -> None:
        await asyncio.to_thread(self._send, email, token)
