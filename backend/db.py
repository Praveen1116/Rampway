import os
from collections.abc import Generator
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

load_dotenv()

_DEFAULT_DB = "./backend/rampway.db"
SQLITE_PATH = os.getenv("SQLITE_PATH", _DEFAULT_DB)

# Resolve relative paths from repo root for predictable behavior
db_file = Path(SQLITE_PATH)
if not db_file.is_absolute():
    repo_root = Path(__file__).resolve().parent.parent
    db_file = (repo_root / db_file).resolve()
db_file.parent.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{db_file}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    future=True,
)


@event.listens_for(engine, "connect")
def _enable_sqlite_fks(dbapi_conn, _connection_record) -> None:
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    # Ensure models are imported so metadata includes every table
    from backend import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    # Lightweight additive migration for existing SQLite databases
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(action_queue)")}
        if "action_type" not in cols:
            conn.exec_driver_sql("ALTER TABLE action_queue ADD COLUMN action_type VARCHAR(32)")

