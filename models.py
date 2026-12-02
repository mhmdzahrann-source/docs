from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from database import Base


class Config(Base):
    """Singleton-ish settings row holding Instagram credentials."""

    __tablename__ = "config"

    id = Column(Integer, primary_key=True, index=True)
    access_token = Column(Text, nullable=True)
    page_id = Column(String(64), nullable=True)
    instagram_business_account_id = Column(String(64), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(String(128), nullable=False, index=True)
    post_thumbnail_url = Column(Text, nullable=True)
    post_caption = Column(Text, nullable=True)
    keywords = Column(Text, nullable=False)  # comma-separated
    comment_reply = Column(Text, nullable=False)
    dm_message = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def keyword_list(self):
        return [k.strip().lower() for k in self.keywords.split(",") if k.strip()]


class ProcessedComment(Base):
    __tablename__ = "processed_comments"

    id = Column(Integer, primary_key=True, index=True)
    comment_id = Column(String(128), unique=True, nullable=False, index=True)
    campaign_id = Column(Integer, nullable=True)
    processed_at = Column(DateTime, default=datetime.utcnow)


# ---------- WhatsApp reservation bot ----------


class WhatsAppConfig(Base):
    """Singleton-ish settings row for the WhatsApp Business (Cloud API) bot."""

    __tablename__ = "whatsapp_config"

    id = Column(Integer, primary_key=True, index=True)
    access_token = Column(Text, nullable=True)
    phone_number_id = Column(String(64), nullable=True)
    business_name = Column(String(128), nullable=True)
    business_name_ar = Column(String(128), nullable=True)
    contact_phone = Column(String(32), nullable=True)  # digits only, shown to customers
    owner_phone = Column(String(32), nullable=True)  # digits only, gets new-booking alerts
    opening_hours = Column(Text, nullable=True)
    location = Column(Text, nullable=True)
    max_party_size = Column(Integer, default=20)
    bot_enabled = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WhatsAppConversation(Base):
    """Where each customer is in the booking flow."""

    __tablename__ = "whatsapp_conversations"

    id = Column(Integer, primary_key=True, index=True)
    wa_id = Column(String(32), unique=True, nullable=False, index=True)
    profile_name = Column(String(128), nullable=True)
    lang = Column(String(2), default="ar")
    state = Column(String(32), default="new")
    data = Column(Text, default="{}")  # JSON scratch space for the booking in progress
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Reservation(Base):
    __tablename__ = "reservations"

    id = Column(Integer, primary_key=True, index=True)
    wa_id = Column(String(32), nullable=False, index=True)
    service = Column(String(32), nullable=True)  # key of booking.SERVICES
    package = Column(String(32), nullable=True)
    customer_name = Column(String(128), nullable=False)
    date = Column(String(10), nullable=False)  # YYYY-MM-DD
    time = Column(String(5), nullable=False)  # HH:MM (24h)
    guests = Column(Integer, nullable=False)  # number of people
    lang = Column(String(2), default="ar")
    status = Column(String(16), default="pending")  # pending | confirmed | declined | cancelled
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ProcessedWhatsAppMessage(Base):
    __tablename__ = "processed_whatsapp_messages"

    id = Column(Integer, primary_key=True, index=True)
    message_id = Column(String(128), unique=True, nullable=False, index=True)
    processed_at = Column(DateTime, default=datetime.utcnow)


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
    created_at = Column(DateTime, default=datetime.utcnow)

    redemptions = relationship(
        "PassRedemption", back_populates="training_pass", order_by="PassRedemption.redeemed_at", cascade="all, delete-orphan"
    )

    @property
    def used(self) -> int:
        return len(self.redemptions)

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
