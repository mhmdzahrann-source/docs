import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/passes.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    import models  # noqa: F401  (ensures models are registered before create_all)

    Base.metadata.create_all(bind=engine)
    _add_missing_columns()


def _add_missing_columns():
    """Tiny migration: add columns introduced after the first deploy."""

    insp = inspect(engine)
    if "training_passes" not in insp.get_table_names():
        return
    have = {c["name"] for c in insp.get_columns("training_passes")}
    with engine.begin() as conn:
        if "approved" not in have:
            conn.execute(text("ALTER TABLE training_passes ADD COLUMN approved BOOLEAN NOT NULL DEFAULT 1"))
        if "self_registered" not in have:
            conn.execute(text("ALTER TABLE training_passes ADD COLUMN self_registered BOOLEAN NOT NULL DEFAULT 0"))
        for col in ("cycle_start", "renewals"):
            if col not in have:
                conn.execute(text(f"ALTER TABLE training_passes ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0"))
        if "prior_used" not in have:
            conn.execute(text("ALTER TABLE training_passes ADD COLUMN prior_used INTEGER NOT NULL DEFAULT 0"))
