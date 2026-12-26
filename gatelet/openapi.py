"""API docs: describe the routes in the OpenAPI format and show Swagger UI."""
import re
import secrets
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
  <script nonce="NONCE" src="{CDN}/swagger-ui-bundle.js" crossorigin="anonymous"
    integrity="sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"></script>
  <script nonce="NONCE">
    SwaggerUIBundle({{url: "openapi.json", dom_id: "#docs", validatorUrl: null}});
  </script>
</body>
</html>
"""


def describe_type(param):
    schema = {"type": TYPES.get(param.annotation, "string")}
    if param.default not in (param.empty, None):
        schema["default"] = param.default
    if "password" in param.name:
        schema["format"] = "password"
    return schema


def is_in_path(param, path):
    return f"{{{param.name}}}" in path


def describe_param(param, path):
    in_path = is_in_path(param, path)
    return {
        "name": param.name,
        "in": "path" if in_path else "query",
        "required": in_path or param.default is param.empty,
        "schema": describe_type(param),
    }


def describe_body(params):
    return {"content": {"application/json": {"schema": {
        "type": "object",
        "properties": {p.name: describe_type(p) for p in params},
        "required": [p.name for p in params if p.default is p.empty],
    }}}}


def describe_route(method, path, func, params, login):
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
        in_body = [p for p in params.values() if method != "GET" and not is_in_path(p, path)]
        in_url = [p for p in params.values() if p not in in_body]
        if in_url:
            result["parameters"] = [describe_param(p, path) for p in in_url]
        if in_body:
            result["requestBody"] = describe_body(in_body)
        result["responses"]["422"] = {"description": "A value is missing or has the wrong type"}
    if login:
        result["security"] = [{"token": []}]
        result["responses"]["401"] = {"description": "Log in first"}
    return result


def openapi(app):
    """Built from the routes on every request, so it is always up to date."""
    paths = {}
    for method, path, func, params, login in app.routes:
        if method != "WEBSOCKET":  # OpenAPI cannot describe WebSockets
            # The first matching route answers, so it is the one to show
            paths.setdefault(path, {}).setdefault(
                method.lower(), describe_route(method, path, func, params, login)
            )
    result = {
        "openapi": "3.1.0",
        "info": {"title": app.title, "version": app.version},
        "paths": paths,
    }
    if any(login for *_, login in app.routes):
        scheme = {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
        result["components"] = {"securitySchemes": {"token": scheme}}
    return result


def docs_page(app):
    nonce = secrets.token_urlsafe(16)
    page = Html(PAGE.replace("NONCE", nonce).replace("TITLE", escape(app.title)))
    page.nonce = nonce
    return page
