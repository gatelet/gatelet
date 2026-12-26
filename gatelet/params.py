"""Turn the values in a request into typed function arguments."""
import math


def to_bool(text):
    values = {"true": True, "1": True, "false": False, "0": False}
    if text.lower() not in values:
        raise ValueError
    return values[text.lower()]


def to_float(text):
    number = float(text)
    if not math.isfinite(number):  # "nan" and "inf" slip past checks such as price < 0
        raise ValueError
    return number


CONVERTERS = {str: str, int: int, float: to_float, bool: to_bool}


def convert(kind, value):
    """Text comes from a URL or a form. JSON also has numbers, true and false."""
    if isinstance(value, str):
        return CONVERTERS[kind](value)
    if kind is float and type(value) in (int, float):
        return to_float(value)
    if type(value) is not kind:
        raise ValueError
    return value


def read_params(params, raw):
    """Return (arguments, errors) for a function's parameters."""
    args, errors = {}, {}

    for name, param in params.items():
        if name not in raw:
            if param.default is param.empty:
                errors[name] = "missing"
            continue

        kind = str if param.annotation is param.empty else param.annotation
        try:
            args[name] = convert(kind, raw[name])
        except (ValueError, OverflowError):
            errors[name] = f"must be {kind.__name__}"

    return args, errors
