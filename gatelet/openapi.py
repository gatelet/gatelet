"""API docs: describe the routes in the OpenAPI format and show Swagger UI."""
import re
from html import escape

from .views import Html

TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}
CDN = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0"

PAGE = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>TITLE</title>
  <link rel="stylesheet" href="{CDN}/swagger-ui.css" crossorigin="anonymous"
    integrity="sha384-z/AtSaOHGn5MJ5auAHXUypohywlIWLBZo1jeGmhdpVIbCnFhxAH92cwdV41oyINc">
</head>
<body>
  <div id="docs">The docs page needs internet access to load Swagger UI.</div>
  <script src="{CDN}/swagger-ui-bundle.js" crossorigin="anonymous"
    integrity="sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"></script>
  <script>
    SwaggerUIBundle({{url: "openapi.json", dom_id: "#docs", validatorUrl: null}});
  </script>
</body>
</html>
"""


def describe_param(param, path):
    schema = {"type": TYPES.get(param.annotation, "string")}
    in_path = f"{{{param.name}}}" in path
    if param.default not in (param.empty, None):
        schema["default"] = param.default
    return {
        "name": param.name,
        "in": "path" if in_path else "query",
        "required": in_path or param.default is param.empty,
        "schema": schema,
    }


def describe_route(method, path, func, params):
    # Group by file: product_controller.py becomes "product"
    group = func.__module__.split(".")[-1].replace("_controller", "")
    result = {
        "tags": ["default" if group in ("main", "__main__") else group],
        "summary": func.__name__.replace("_", " ").capitalize(),
        "description": (func.__doc__ or "").strip(),
        "operationId": re.sub(r"\W+", "_", f"{method.lower()}{path}").strip("_"),
        "responses": {"200": {"description": "Success"}},
    }
    if params:
        result["parameters"] = [describe_param(p, path) for p in params.values()]
        result["responses"]["422"] = {"description": "A value is missing or has the wrong type"}
    return result


def openapi(app):
    """Built from the routes on every request, so it is always up to date."""
    paths = {}
    for method, path, func, params in app.routes:
        if method != "WEBSOCKET":  # OpenAPI cannot describe WebSockets
            # The first matching route answers, so it is the one to show
            paths.setdefault(path, {}).setdefault(
                method.lower(), describe_route(method, path, func, params)
            )
    return {
        "openapi": "3.1.0",
        "info": {"title": app.title, "version": app.version},
        "paths": paths,
    }


def docs_page(app):
    return Html(PAGE.replace("TITLE", escape(app.title)))
