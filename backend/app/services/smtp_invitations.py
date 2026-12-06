"""Compatibility exports for the SMTP invitation adapter."""

from app.infrastructure import smtp_invitations as _adapter
from app.infrastructure.smtp_invitations import SmtpInvitationDelivery as SmtpInvitationDelivery

# Preserve the historical monkeypatch point for SMTP without loading it here.
smtplib = _adapter.smtplib
