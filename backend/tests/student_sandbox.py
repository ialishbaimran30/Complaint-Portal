"""Isolated test app: never load .env, contact PostgreSQL, or use private uploads.

Run via tests/test_student_portal.py, or serve with:
python tests/student_sandbox.py (API at 127.0.0.1:8001).
"""
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".test-tools" / "python"))
sys.path.insert(0, str(ROOT / "backend"))

import sqlalchemy
from sqlalchemy import event
from sqlalchemy.pool import StaticPool

engine = sqlalchemy.create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)

@event.listens_for(engine, "connect")
def foreign_keys(connection, _record):
    connection.execute("PRAGMA foreign_keys=ON")

with patch.dict(os.environ, {
    "DB_USER": "test", "DB_PASSWORD": "test", "DB_NAME": "test",
    "DB_PORT": "5432", "FRONTEND_ORIGIN": "http://localhost:5174",
    "COOKIE_SECURE": "false",
    "COOKIE_SAMESITE": "lax", "DATABASE_URL": "", "FRONTEND_URL": "",
    "UNIVOICE_ESCALATION_EMAIL_ENABLED": "false",
    "UNIVOICE_LOAD_DOTENV": "false",
}), patch("dotenv.load_dotenv"), patch("sqlalchemy.create_engine", return_value=engine):
    import main
    import auth
    import account
    import guided
    import seed_guided
    from staff import routes, models

# Synthetic sender configuration only; never load private mail settings in tests.
import runtime_config
runtime_config.LOCAL_FILE_ENABLED = False
os.environ['BREVO_API_KEY'] = 'synthetic-test-key'
os.environ['BREVO_SENDER_EMAIL'] = 'sender@example.com'

# SQLite has no timezone-aware timestamp type; restore UTC on test loads only.
@event.listens_for(auth.SessionLocal, "loaded_as_persistent")
def restore_utc(_session, instance):
    for column in instance.__table__.columns:
        value = getattr(instance, column.key)
        if isinstance(value, datetime) and value.tzinfo is None:
            setattr(instance, column.key, value.replace(tzinfo=timezone.utc))

uploads = tempfile.TemporaryDirectory(prefix="univoice-test-")
guided.UPLOAD_DIR = Path(uploads.name)
app = main.app

def reset():
    auth.Base.metadata.drop_all(engine)
    auth.Base.metadata.create_all(engine)
    seed_guided.seed()

if __name__ == "__main__":
    import uvicorn
    reset()
    # Disposable fixture for local browser verification only.
    with auth.SessionLocal.begin() as db:
        db.add(auth.User(email="2024ce71@student.uet.edu.pk", role="student",
                         password_hash=auth.password_hasher.hash("UniVoiceTest123!")))
    uvicorn.run(app, host="127.0.0.1", port=8001)
