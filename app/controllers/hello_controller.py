from app.models.greeting import make_greeting
from app.views import hello_page


def show(name: str, times: int = 1):
    """JSON response."""
    return {"message": make_greeting(name, times)}


def page(name: str):
    """HTML response."""
    return hello_page(name, make_greeting(name))
