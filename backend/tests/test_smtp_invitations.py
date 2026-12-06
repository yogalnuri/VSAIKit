from unittest.mock import patch

import pytest

from app.core.config import Settings
from app.identity.invitation_delivery import InvitationDeliveryError
from app.services.smtp_invitations import SmtpInvitationDelivery


def settings(**overrides):
    values = {
        "DATABASE_URL": "postgresql+asyncpg://localhost/test",
        "JWT_SECRET_KEY": "test-key",
        "INVITATION_WEB_URL": "https://app.example.test",
        "SMTP_HOST": "smtp.example.test",
        "SMTP_USERNAME": "sender",
        "SMTP_PASSWORD": "test-password",
        "SMTP_FROM": "sender@example.test",
    }
    return Settings(_env_file=None, **(values | overrides))


@pytest.mark.asyncio
async def test_invitation_uses_tls_and_does_not_send_token_in_url_query():
    with patch("app.services.smtp_invitations.smtplib.SMTP") as smtp:
        connection = smtp.return_value.__enter__.return_value
        connection.send_message.return_value = {}
        await SmtpInvitationDelivery(settings()).send("user@example.test", "synthetic-token")
    connection.starttls.assert_called_once()
    connection.login.assert_called_once_with("sender", "test-password")
    message = connection.send_message.call_args.args[0]
    assert message["To"] == "user@example.test"
    assert "https://app.example.test/activate#token=synthetic-token" in message.get_content()
    assert "synthetic-token" not in message["Subject"]


@pytest.mark.asyncio
async def test_invitation_rejects_insecure_url_and_smtp_failure():
    with patch("app.services.smtp_invitations.smtplib.SMTP") as smtp:
        with pytest.raises(InvitationDeliveryError):
            await SmtpInvitationDelivery(settings(INVITATION_WEB_URL="http://remote.example.test")).send(
                "user@example.test", "synthetic-token"
            )
        smtp.assert_not_called()
        smtp.side_effect = OSError("unavailable")
        with pytest.raises(InvitationDeliveryError):
            await SmtpInvitationDelivery(settings()).send("user@example.test", "synthetic-token")


@pytest.mark.asyncio
async def test_local_delivery_is_confined_to_mailpit_and_loopback():
    local = settings(
        INVITATION_DELIVERY_MODE="local", INVITATION_WEB_URL="http://127.0.0.1:3000",
        SMTP_HOST="mailpit", SMTP_PORT=1025,
    )
    with patch("app.services.smtp_invitations.smtplib.SMTP") as smtp:
        connection = smtp.return_value.__enter__.return_value
        connection.send_message.return_value = {}
        await SmtpInvitationDelivery(local).send("user@example.test", "synthetic-token")
        smtp.assert_called_once_with("mailpit", 1025, timeout=10)
        connection.starttls.assert_not_called()
        connection.login.assert_not_called()
        assert "http://127.0.0.1:3000/activate#token=synthetic-token" in (
            connection.send_message.call_args.args[0].get_content()
        )
    for bad in (
        {"SMTP_HOST": "smtp.example.test"},
        {"SMTP_PORT": 587},
        {"INVITATION_WEB_URL": "https://app.example.test"},
    ):
        with pytest.raises(InvitationDeliveryError):
            SmtpInvitationDelivery(local.model_copy(update=bad)).validate_configuration()
