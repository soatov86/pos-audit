"""Savdo terminali (POS) — konfiguratsiya."""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")


class Config:
    SECRET_FILE = os.path.join(DATA_DIR, "secret.key")
    DB_PATH = os.environ.get("POS_DB", os.path.join(DATA_DIR, "pos.db"))
    SECRET_KEY = os.environ.get("POS_SECRET", "dev-secret-change-me")
    PERMANENT_SESSION_LIFETIME = 8 * 3600
    JSON_AS_ASCII = False
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
    HOST = os.environ.get("POS_HOST", "127.0.0.1")
    PORT = int(os.environ.get("POS_PORT", "8080"))
