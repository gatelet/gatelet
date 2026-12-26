"""Read the values sent in the body of a request."""
import json
from urllib.parse import parse_qsl

MAX_BODY = 1_000_000  # bytes


class BadBody(ValueError):
    pass


def read_body(headers, body):
    """Return {name: value} from a JSON object or an HTML form."""
    kind = headers.get("content-type", "").split(";")[0].strip().lower()
    try:
        if body and kind == "application/json":
            values = json.loads(body)
            if not isinstance(values, dict):
                raise BadBody("The JSON body must be an object")
            return values
        if body and kind == "application/x-www-form-urlencoded":
            return dict(parse_qsl(body.decode(), keep_blank_values=True))
    except BadBody:
        raise
    except (ValueError, RecursionError):
        raise BadBody("The body is not valid") from None
    return {}
