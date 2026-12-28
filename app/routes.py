"""All URLs in one place."""
from app.controllers import (
    ai_controller,
    chat_controller,
    demo_controller,
    hello_controller,
    product_controller,
)


def register(app):
    app.get("/hello/{name}")(hello_controller.show)
    app.get("/page/{name}")(hello_controller.page)
    app.get("/async")(demo_controller.wait_async)
    app.get("/thread")(demo_controller.wait_thread)
    app.websocket("/ws/{name}")(chat_controller.echo)
    app.get("/products")(product_controller.index)
    app.post("/products")(product_controller.create)
    app.get("/ai")(ai_controller.index)
    # Each call costs money. Add login=True before others can open the app:
    # app.post("/ai/{name}", login=True)
    app.post("/ai/{name}")(ai_controller.run)
