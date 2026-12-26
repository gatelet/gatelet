"""Passwords and login tokens, using standard algorithms from Python itself.

Passwords: scrypt with a random salt. Tokens: JWT signed with HMAC-SHA256.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from .env import add_setting

# Slow on purpose: about 0.2 seconds and 32 MB for each guess.
COST, BLOCK, PARALLEL = 2**15, 8, 3
MAX_PASSWORD = 1000  # characters


def to_text(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def to_bytes(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def scrypt(password, salt, cost, block, parallel):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=cost, r=block, p=parallel,
        maxmem=256 * cost * block, dklen=32,
    )


def hash_password(password):
    """Text to save in your database instead of the password."""
    if not 0 < len(password) <= MAX_PASSWORD:
        raise ValueError(f"A password needs 1 to {MAX_PASSWORD} characters")
    salt = secrets.token_bytes(16)
    key = scrypt(password, salt, COST, BLOCK, PARALLEL)
    return f"scrypt${COST}${BLOCK}${PARALLEL}${to_text(salt)}${to_text(key)}"


# Compared when the user does not exist, so both cases take the same time.
NO_USER = f"scrypt${COST}${BLOCK}${PARALLEL}${to_text(bytes(16))}${to_text(bytes(32))}"


def check_password(password, saved):
    """True if the password matches. Pass saved=None if the user does not exist."""
    _, cost, block, parallel, salt, key = (saved or NO_USER).split("$")
    if len(password) > MAX_PASSWORD:
        return False
    new = scrypt(password, to_bytes(salt), int(cost), int(block), int(parallel))
    return hmac.compare_digest(new, to_bytes(key)) and bool(saved)


def secret_key():
    key = os.getenv("SECRET_KEY", "")
    if not key and os.getenv("GATELET_TIPS") == "1":  # only in "gatelet run", never on a server
        new = secrets.token_hex(32)
        if add_setting("SECRET_KEY", new):
            os.environ["SECRET_KEY"] = key = new
            print("Login needs a SECRET_KEY, so a new one was added to .env", flush=True)
    if len(key) < 32:
        raise RuntimeError(
            "Login needs SECRET_KEY in .env, with 32 characters or more. Make one with: "
            'python -c "import secrets; print(secrets.token_hex(32))"'
        )
    return key.encode()


HEADER = to_text(b'{"alg":"HS256","typ":"JWT"}')


def sign(text):
    return to_text(hmac.new(secret_key(), text.encode(), hashlib.sha256).digest())


def make_token(user, minutes=60):
    """A signed token that proves who the user is. It can be read, but not changed."""
    now = int(time.time())
    claims = {"sub": str(user), "iat": now, "exp": now + int(minutes * 60)}
    text = f"{HEADER}.{to_text(json.dumps(claims).encode())}"
    return f"{text}.{sign(text)}"


def read_token(token):
    """The user in the token, or None if it is changed, expired or not ours."""
    text, _, signature = token.rpartition(".")
    # Only our own header is accepted, so a token cannot choose a weaker algorithm.
    if not text.startswith(HEADER + ".") or not token.isascii():
        return None
    if not hmac.compare_digest(signature, sign(text)):
        return None
    try:
        claims = json.loads(to_bytes(text.split(".")[1]))
        return claims["sub"] if claims["exp"] > time.time() else None
    except (ValueError, KeyError, TypeError):  # signed with our key by another program
        return None


def user_from(headers):
    kind, _, token = headers.get("authorization", "").partition(" ")
    return read_token(token.strip()) if kind.lower() == "bearer" else None
