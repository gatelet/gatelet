"""The database your models use. Set DATABASE_URL or DB_* in .env."""
import os

from gatelet.db import connect, url_from_env

db = connect(url_from_env("sqlite:///app.db"), pool=int(os.getenv("DB_POOL", 5)))
