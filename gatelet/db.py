"""One way to connect to common databases. Drivers are imported only when used."""
import importlib
import os
import queue
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from urllib.parse import parse_qs, quote, unquote, urlsplit

# Quoted text and comments are matched first, so a ? inside them is left alone.
OTHER = r'"(?:[^"]|"")*"|`[^`]*`|--[^\n]*|/\*[\s\S]*?\*/|\?'
PATTERNS = {
    "postgres": re.compile(r"'(?:[^']|'')*'|" + OTHER),
    "mysql": re.compile(r"'(?:\\[\s\S]|''|[^'\\])*'|" + OTHER),
}

SQLITE_TURN = 0.02  # seconds

# A list with the number of queries in this request, when tips are on
query_count = ContextVar("query_count", default=None)


def driver(module, package):
    try:
        return importlib.import_module(module)
    except ImportError:
        raise ImportError(f"Run: pip install {package}") from None


@lru_cache(maxsize=500)
def to_percent_style(sql, dialect):
    """Change ? to %s for drivers that need it."""
    sql = sql.replace("%", "%%")
    return PATTERNS[dialect].sub(lambda m: "%s" if m[0] == "?" else m[0], sql)


class Transaction:
    """Queries that share one connection."""

    def __init__(self, connection, dialect, turn=None):
        self.connection, self.dialect, self.turn = connection, dialect, turn

    def _run(self, sql, params, fetch):
        """fetch is None, "one" or "all"."""
        count = query_count.get()
        if count is not None:
            count[0] += 1
        # SQLite pauses Python at every row, so many threads reading at once slow each
        # other down. Short reads take turns. After a long one, the others stop waiting.
        waited = bool(self.turn and fetch) and self.turn.acquire(timeout=SQLITE_TURN)
        try:
            return self._query(sql, params, fetch)
        finally:
            if waited:
                self.turn.release()

    def _query(self, sql, params, fetch):
        if self.dialect in PATTERNS:
            sql = to_percent_style(sql, self.dialect)
        cursor = self.connection.cursor()
        try:
            cursor.execute(sql, tuple(params))
            if not fetch:
                return cursor.rowcount
            if cursor.description is None:
                return []
            names = [column[0] for column in cursor.description]
            if fetch == "one":
                row = cursor.fetchone()  # does not load the other rows
                rows = [] if row is None else [row]
            else:
                rows = cursor.fetchall()
            return [dict(zip(names, row)) for row in rows]
        finally:
            cursor.close()

    def execute(self, sql, params=()):
        """INSERT, UPDATE, DELETE: returns the number of rows changed."""
        return self._run(sql, params, fetch=None)

    def all(self, sql, params=()):
        """Every row, as a list of dicts."""
        return self._run(sql, params, fetch="all")

    def one(self, sql, params=()):
        """The first row, or None."""
        rows = self._run(sql, params, fetch="one")
        return rows[0] if rows else None


class Database:
    """A SQL database with a small, thread-safe connection pool."""

    def __init__(self, dialect, create, size, wait=10):
        self.dialect, self.create, self.wait = dialect, create, wait
        self.turn = threading.Lock() if dialect == "sqlite" else None
        self.slots = queue.LifoQueue()
        for _ in range(size):
            self.slots.put(None)  # connections are opened when first needed

    @contextmanager
    def transaction(self):
        """All queries succeed together, or none are saved."""
        try:
            connection = self.slots.get(timeout=self.wait)
        except queue.Empty:
            raise TimeoutError("No free database connection") from None
        try:
            if connection is None:
                connection = self.create()
            yield Transaction(connection, self.dialect, self.turn)
            connection.commit()
        except BaseException:
            if connection is not None:
                try:
                    connection.rollback()
                except Exception:  # broken connection: open a new one next time
                    connection = None
            raise
        finally:
            self.slots.put(connection)

    def execute(self, sql, params=()):
        with self.transaction() as tx:
            return tx.execute(sql, params)

    def all(self, sql, params=()):
        with self.transaction() as tx:
            return tx.all(sql, params)

    def one(self, sql, params=()):
        with self.transaction() as tx:
            return tx.one(sql, params)


def open_sqlite(sqlite3, path):
    connection = sqlite3.connect(path, timeout=10, check_same_thread=False)
    try:
        # Faster saves, and reading continues while another request saves
        connection.execute("PRAGMA journal_mode=WAL").close()
    except sqlite3.OperationalError:
        pass  # a read-only file, or busy: it still works, only slower
    return connection


def url_from_env(default=None):
    """DATABASE_URL if set, otherwise built from the DB_* settings."""
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]

    kind = os.getenv("DB_TYPE", "").strip().lower()
    if not kind:
        return default
    name = os.getenv("DB_NAME", "")
    if kind == "sqlite":
        return f"sqlite:///{name or 'app.db'}"

    encode = lambda value: quote(value, safe="")  # so @ : / # need no escaping
    user, password = os.getenv("DB_USER", ""), os.getenv("DB_PASSWORD", "")
    login = encode(user) + (f":{encode(password)}" if password else "")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "")
    options = os.getenv("DB_OPTIONS", "")

    url = f"{kind}://{login + '@' if login else ''}{host}"
    url += f":{port}" if port else ""
    url += f"/{encode(name)}" if name else ""
    return url + (f"?{options}" if options else "")


def connect(url, pool=5):
    """Return a Database for SQL, or the driver's own client for NoSQL."""
    scheme = url.split("://", 1)[0].lower()
    parts = urlsplit(url)
    user, password = unquote(parts.username or ""), unquote(parts.password or "")
    name = unquote(parts.path.lstrip("/"))

    if scheme == "sqlite":
        sqlite3 = driver("sqlite3", "pysqlite3")
        path = url.split(":///", 1)[1]
        return Database(
            "sqlite",
            lambda: open_sqlite(sqlite3, path),
            1 if path == ":memory:" else pool,
        )

    if scheme in ("postgres", "postgresql"):
        psycopg = driver("psycopg", '"psycopg[binary]"')
        return Database("postgres", lambda: psycopg.connect(url), pool)

    if scheme in ("mysql", "mariadb"):
        pymysql = driver("pymysql", "pymysql")
        return Database("mysql", lambda: pymysql.connect(
            host=parts.hostname, port=parts.port or 3306, user=user,
            password=password, database=name, charset="utf8mb4",
        ), pool)

    if scheme == "mssql":
        pyodbc = driver("pyodbc", "pyodbc")
        braces = lambda value: "{" + value.replace("}", "}}") + "}"
        trust = parse_qs(parts.query).get("trust", ["no"])[0]
        text = (
            "DRIVER={ODBC Driver 18 for SQL Server};"
            f"SERVER={parts.hostname},{parts.port or 1433};DATABASE={braces(name)};"
            f"UID={braces(user)};PWD={braces(password)};TrustServerCertificate={trust}"
        )
        return Database("mssql", lambda: pyodbc.connect(text), pool)

    if scheme in ("mongodb", "mongodb+srv"):
        pymongo = driver("pymongo", "pymongo")
        return pymongo.MongoClient(url).get_default_database()

    if scheme in ("redis", "rediss"):
        redis = driver("redis", "redis")
        return redis.from_url(url, decode_responses=True)

    raise ValueError(f"Unsupported database: {scheme}")
