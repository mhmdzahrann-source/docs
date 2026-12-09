from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from database import Base


# ---------- Training passes (QR code with N sessions) ----------


class TrainingPass(Base):
    """A trainee's pass: one QR code worth `total_sessions` sessions.

    The QR code holds a link with the secret `code`. Each time the coach
    scans it one session is used; when none are left the pass is expired.
    """

    __tablename__ = "training_passes"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    phone = Column(String(32), nullable=True)  # digits only
    package = Column(String(64), nullable=True)
    total_sessions = Column(Integer, nullable=False, default=4)
    notes = Column(Text, nullable=True)
    # Self-registered passes wait for the coach to confirm payment before a scan counts.
    approved = Column(Boolean, nullable=False, default=True, server_default="1")
    self_registered = Column(Boolean, nullable=False, default=False, server_default="0")
    # Sessions already taken before this pass existed (told at sign-up).
    prior_used = Column(Integer, nullable=False, default=0, server_default="0")
    # Renewals: scans before `cycle_start` belong to earlier packages (kept for history).
    cycle_start = Column(Integer, nullable=False, default=0, server_default="0")
    renewals = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, default=datetime.utcnow)

    redemptions = relationship(
        "PassRedemption", back_populates="training_pass", order_by="PassRedemption.redeemed_at", cascade="all, delete-orphan"
    )

    @property
    def current_redemptions(self) -> list:
        """Scans that belong to the current package (after the last renewal)."""
        return self.redemptions[self.cycle_start or 0 :]

    @property
    def used(self) -> int:
        return (self.prior_used or 0) + len(self.current_redemptions)

    @property
    def remaining(self) -> int:
        return max(self.total_sessions - self.used, 0)

    @property
    def expired(self) -> bool:
        return self.remaining == 0


class PassRedemption(Base):
    """One used session on a pass (one row per scan that counted)."""

    __tablename__ = "pass_redemptions"

    id = Column(Integer, primary_key=True, index=True)
    pass_id = Column(Integer, ForeignKey("training_passes.id"), nullable=False, index=True)
    redeemed_at = Column(DateTime, default=datetime.utcnow, nullable=False)  # UTC
    local_date = Column(String(10), nullable=False)  # YYYY-MM-DD in Cairo time

    training_pass = relationship("TrainingPass", back_populates="redemptions")
