import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class IdentityBase(DeclarativeBase):
    pass


class IdentityProvider(IdentityBase):
    __tablename__ = "identity_providers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    issuer: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(512), nullable=False)
    encrypted_secret: Mapped[str] = mapped_column(Text, nullable=False)
    token_auth_method: Mapped[str] = mapped_column(String(32), nullable=False)
    pkce_s256_supported: Mapped[bool] = mapped_column(Boolean, nullable=False)
    trust_email_claim: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class IdentityUser(IdentityBase):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('administrator', 'manager', 'developer')", name="ck_identity_user_role"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_minutes: Mapped[int | None] = mapped_column(Integer)


class ExternalIdentityBinding(IdentityBase):
    __tablename__ = "external_identity_bindings"
    __table_args__ = (
        UniqueConstraint("issuer", "subject", name="uq_external_identity_issuer_subject"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    issuer: Mapped[str] = mapped_column(String(512), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)


class Activation(IdentityBase):
    __tablename__ = "activations"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdentityGroup(IdentityBase):
    __tablename__ = "groups"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))


class GroupMembership(IdentityBase):
    __tablename__ = "group_memberships"
    __table_args__ = (UniqueConstraint("user_id", "group_id", name="uq_identity_membership"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), index=True, nullable=False
    )
    is_manager: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ResourceGrant(IdentityBase):
    __tablename__ = "resource_grants"
    __table_args__ = (
        UniqueConstraint("group_id", "resource_type", "resource_id", name="uq_identity_resource_grant"),
        UniqueConstraint("user_id", "resource_type", "resource_id", name="uq_identity_user_resource_grant"),
        CheckConstraint(
            "resource_type IN ('agent', 'prompt', 'model', 'skill', 'mcp', 'project')",
            name="ck_identity_resource_type",
        ),
        CheckConstraint(
            "(group_id IS NULL) <> (user_id IS NULL)",
            name="ck_identity_resource_grant_target",
        ),
        CheckConstraint("access_level IN ('read', 'write')", name="ck_identity_resource_grant_access"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), index=True, nullable=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    resource_type: Mapped[str] = mapped_column(String(20), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    access_level: Mapped[str] = mapped_column(String(10), default="write", server_default="write", nullable=False)
