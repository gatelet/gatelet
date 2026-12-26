from app.models import product
from app.routes import register
from gatelet import App

app = App()
register(app)
product.create_table()


if __name__ == "__main__":
    app.run()
