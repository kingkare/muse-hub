"""Invite-code model for invite-only account registration."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin


class InviteCode(IdMixin, CreatedAtMixin, Base):
    """A single-use or limited-use code that can create a console account."""

    __tablename__ = "invite_codes"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'member')", name="ck_invite_codes_role"),
        CheckConstraint("max_uses >= 1 AND max_uses <= 100", name="ck_invite_codes_max_uses"),
        CheckConstraint("used_count >= 0", name="ck_invite_codes_used_count"),
    )

    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    note: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    role: Mapped[str] = mapped_column(String(16), default="admin", nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
