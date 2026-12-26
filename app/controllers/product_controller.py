from app.models import product


def index():
    return {"products": product.all_products()}


def create(name: str):
    product.add(name)
    return {"added": name}
