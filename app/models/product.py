"""Product model. Works with the SQL databases."""
from app.database import db

ID_COLUMN = {
    "sqlite": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "postgres": "SERIAL PRIMARY KEY",
    "mysql": "INT AUTO_INCREMENT PRIMARY KEY",
    "mssql": "INT IDENTITY PRIMARY KEY",
}


def create_table():
    columns = f"(id {ID_COLUMN[db.dialect]}, name VARCHAR(100) NOT NULL)"
    if db.dialect == "mssql":
        db.execute(f"IF OBJECT_ID('products') IS NULL CREATE TABLE products {columns}")
    else:
        db.execute(f"CREATE TABLE IF NOT EXISTS products {columns}")


def add(name):
    db.execute("INSERT INTO products (name) VALUES (?)", [name[:100]])


def all_products():
    return db.all("SELECT id, name FROM products ORDER BY id")
