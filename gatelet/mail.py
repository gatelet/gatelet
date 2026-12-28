"""Read and send mail with Gmail, Outlook, Yahoo, Resend or any mailbox with IMAP and SMTP.

The account is set in .env. Only Python itself is needed.
"""
import email.utils
import imaplib
import json
import os
import re
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from email.policy import default as modern
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .logs import logger

# name: (server for reading, server for sending, its port). None: it can only send.
SERVERS = {
    "gmail": ("imap.gmail.com", "smtp.gmail.com", 465),
    "yahoo": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com", 465),
    "icloud": ("imap.mail.me.com", "smtp.mail.me.com", 587),
    "zoho": ("imap.zoho.com", "smtp.zoho.com", 465),
    "aol": ("imap.aol.com", "smtp.aol.com", 465),
    "gmx": ("imap.gmx.com", "mail.gmx.com", 465),
    "yandex": ("imap.yandex.com", "smtp.yandex.com", 465),
    "fastmail": ("imap.fastmail.com", "smtp.fastmail.com", 465),
    "sendgrid": (None, "smtp.sendgrid.net", 587),
    "mailgun": (None, "smtp.mailgun.org", 587),
    "brevo": (None, "smtp-relay.brevo.com", 587),
    "imap": ("", "", 465),  # any other: its servers are in .env
}
PROVIDERS = ("outlook", "resend", *SERVERS)
MAX_MESSAGES = 50
MAX_SIZE = 500_000  # bytes read of each message, so a large attachment is not downloaded
TIMEOUT = 30

TOKEN_FILE = ".outlook-token"
GRAPH = "https://graph.microsoft.com/v1.0/me"
MICROSOFT = "https://login.microsoftonline.com"
SCOPE = ("offline_access https://graph.microsoft.com/Mail.Read "
         "https://graph.microsoft.com/Mail.Send")
RESEND = "https://api.resend.com"

REASONS = {
    400: "the request was refused as not valid",
    401: "the key or sign-in is wrong or has expired",
    403: "not allowed. Check the permissions, and that your sender address is verified",
    422: "a value was refused. Check the addresses",
    429: "too many requests. Try again later",
}


class MailError(Exception):
    """Something to fix in .env, or a mail service that refused."""


# Settings

def setting(name, value):
    if not (value or "").strip():
        raise MailError(f"Set {name} in .env")
    return value.strip()


def provider():
    name = (os.getenv("MAIL_PROVIDER") or "gmail").strip().lower()
    if name not in PROVIDERS:
        raise MailError(f"MAIL_PROVIDER in .env must be {', '.join(PROVIDERS)}. "
                        "For any other mail app use imap, with MAIL_IMAP_HOST and MAIL_SMTP_HOST")
    return name


def server(kind):
    """Return (host, port) of the IMAP or SMTP server. Settings in .env win."""
    reading, sending, sending_port = SERVERS[provider()]
    if kind == "IMAP":
        host, port = os.getenv("MAIL_IMAP_HOST") or reading, os.getenv("MAIL_IMAP_PORT") or 993
    else:
        host, port = os.getenv("MAIL_SMTP_HOST") or sending, os.getenv("MAIL_SMTP_PORT")
        port = port or sending_port
    if host is None:
        raise MailError(f"{provider()} can send mail, but has no inbox to read")
    try:
        return setting(f"MAIL_{kind}_HOST", host), int(port)
    except ValueError:
        raise MailError(f"MAIL_{kind}_PORT in .env must be a number") from None


def account(kind):
    """Return (address, user name, password). The user name is usually the address."""
    address = setting("MAIL_ADDRESS", os.getenv("MAIL_ADDRESS"))
    password = setting("MAIL_PASSWORD", os.getenv("MAIL_PASSWORD"))
    user = os.getenv("MAIL_USER") or address
    if provider() == "gmail":
        password = password.replace(" ", "")  # Google shows app passwords with spaces
    elif provider() == "sendgrid":
        user = "apikey"  # the same for everyone; the key is the password
    elif provider() == "icloud" and kind == "IMAP":
        user = user.partition("@")[0]  # Apple wants only the name for reading
    return address, user, password


# Text of a message

class PlainText(HTMLParser):
    """The words of an HTML message, without tags, scripts and styles."""

    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "title"):
            self.hidden += 1
        elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "title"):
            self.hidden = max(self.hidden - 1, 0)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(text):
    parser = PlainText()
    parser.feed(text)
    parser.close()
    lines = "".join(parser.parts).split("\n")
    lines = [re.sub(r"[ \t\r\xa0]+", " ", line).strip() for line in lines]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse(uid, data):
    """Turn the bytes of a message into a dict. Never fails, whatever a sender wrote."""
    found = {"id": uid, "from": "", "to": "", "subject": "", "date": "", "text": "",
             "has_attachments": False}
    try:
        message = email.message_from_bytes(data, policy=modern)
        for name in ("from", "to", "subject"):
            found[name] = str(message[name] or "")
        if message["date"] and message["date"].datetime:
            found["date"] = message["date"].datetime.isoformat()
        found["has_attachments"] = any(True for _ in message.iter_attachments())
        body = message.get_body(("plain", "html"))
        if body is not None:
            try:
                text = body.get_content()
            except LookupError:  # an unknown character set
                text = body.get_payload(decode=True).decode("utf-8", "replace")
            is_html = body.get_content_type() == "text/html"
            found["text"] = plain(text) if is_html else text.strip()
    except Exception as error:
        logger.warning("A part of mail %s could not be read: %s", uid, type(error).__name__)
    return found


# IMAP and SMTP: Gmail and most other mailboxes

def imap_read(count, unread):
    host, port = server("IMAP")
    _, user, password = account("IMAP")
    context = ssl.create_default_context()
    with imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=TIMEOUT) as box:
        try:
            box.login(user, password)
        except imaplib.IMAP4.error as error:
            raise MailError(login_help()) from error
        status, data = box.select("INBOX", readonly=True)  # messages stay unread
        if status != "OK":
            raise MailError("The inbox could not be opened")
        total = int(data[0])
        if not total:
            return []
        if unread:  # looks at the newest 5000
            _, data = box.search(None, f"{max(1, total - 4999)}:{total}", "UNSEEN")
            numbers = (data[0] or b"").decode().split()[-count:]
        else:
            numbers = [f"{max(1, total - count + 1)}:{total}"]
        if not numbers:
            return []
        _, data = box.fetch(",".join(numbers), f"(UID BODY.PEEK[]<0.{MAX_SIZE}>)")

    messages = []
    for index, item in enumerate(data):
        if isinstance(item, tuple):
            after = data[index + 1] if index + 1 < len(data) else b""
            about = item[0] + (after if isinstance(after, bytes) else b"")
            uid = re.search(rb"UID (\d+)", about)
            messages.append(parse(uid[1].decode() if uid else "", item[1]))
    return messages[::-1]


def smtp_send(to, subject, text, html_text, reply_to):
    host, port = server("SMTP")
    address, user, password = account("SMTP")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = address, ", ".join(to), subject
    message["Date"] = email.utils.localtime()
    message["Message-ID"] = email.utils.make_msgid(domain=address.rpartition("@")[2])
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content(text)
    if html_text:
        message.add_alternative(html_text, subtype="html")

    context = ssl.create_default_context()
    if port == 465:
        connection = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=context)
    else:
        connection = smtplib.SMTP(host, port, timeout=TIMEOUT)
    with connection:
        if port != 465:
            connection.starttls(context=context)  # fails if the server has no encryption
        try:
            connection.login(user, password)
        except smtplib.SMTPAuthenticationError as error:
            raise MailError(login_help()) from error
        refused = connection.send_message(message)
    if refused:
        raise MailError(f"Not sent to {', '.join(refused)}. The others got it")


def login_help():
    if provider() == "gmail":
        return ("Gmail refused the sign-in. MAIL_PASSWORD must be an app password from "
                "https://myaccount.google.com/apppasswords, not your normal password")
    return ("The mail server refused MAIL_ADDRESS or MAIL_PASSWORD. Many mail apps need an app "
            "password in place of your normal one, or IMAP turned on in their settings")


# Web APIs: Outlook and Resend

def call(service, method, url, token=None, data=None, form=False, headers=None):
    """Send a request and return the JSON reply. Reading is tried again when it is too fast."""
    headers = {"User-Agent": "gatelet", "Accept": "application/json", **(headers or {})}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        kind = "x-www-form-urlencoded" if form else "json"
        headers["Content-Type"] = f"application/{kind}"
        data = (urlencode(data) if form else json.dumps(data)).encode()
    for attempt in range(3):
        try:
            with urlopen(Request(url, data, headers, method=method), timeout=TIMEOUT) as reply:
                return json.loads(reply.read() or b"{}")
        except HTTPError as error:
            details = error.read(2000).decode("utf-8", "replace")
            if error.code == 429 and method == "GET" and attempt < 2:
                wait = error.headers.get("Retry-After", "1")
                time.sleep(min(int(wait) if wait.isdigit() else 1, 5))
                continue
            if form:  # the sign-in explains itself in the reply
                return json.loads(details) if details.startswith("{") else {"error": error.code}
            logger.error("%s replied %s: %s", service, error.code, details)
            reason = REASONS.get(error.code, f"error {error.code}")
            raise MailError(f"{service}: {reason}. The log has the details") from error


def resend_read(count, unread):
    if unread:
        raise MailError("Resend does not know which mail is unread. Read without unread")
    key = setting("RESEND_API_KEY", os.getenv("RESEND_API_KEY"))
    listed = call("Resend", "GET", f"{RESEND}/emails/receiving?limit={count}", key)
    messages = []
    for item in listed.get("data", []):  # the list has no text, so each one is asked for
        address = f"{RESEND}/emails/receiving/{quote(item['id'], safe='')}"
        full = call("Resend", "GET", address, key)
        messages.append({
            "id": item["id"], "from": full.get("from") or "",
            "to": ", ".join(full.get("to") or []), "subject": full.get("subject") or "",
            "date": full.get("created_at") or "",
            "text": (full.get("text") or plain(full.get("html") or "")).strip(),
            "has_attachments": bool(full.get("attachments")),
        })
    return messages


def resend_send(to, subject, text, html_text, reply_to):
    key = setting("RESEND_API_KEY", os.getenv("RESEND_API_KEY"))
    message = {"from": setting("MAIL_ADDRESS", os.getenv("MAIL_ADDRESS")),
               "to": to, "subject": subject, "text": text}
    if html_text:
        message["html"] = html_text
    if reply_to:
        message["reply_to"] = reply_to
    call("Resend", "POST", f"{RESEND}/emails", key, message)


_token = {"value": None, "until": 0}
_token_lock = threading.Lock()


def microsoft(path, **values):
    """Ask Microsoft's sign-in service."""
    client = setting("OUTLOOK_CLIENT_ID", os.getenv("OUTLOOK_CLIENT_ID"))
    tenant = quote(os.getenv("OUTLOOK_TENANT") or "common", safe="")
    return call("Outlook", "POST", f"{MICROSOFT}/{tenant}/oauth2/v2.0/{path}",
                data={"client_id": client, **values}, form=True)


def keep_token(reply):
    """Save the long-lived token in a file only you can read, and the short one in memory."""
    if reply.get("refresh_token"):
        new = Path(TOKEN_FILE + ".new")
        new.unlink(missing_ok=True)
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(reply["refresh_token"])
        os.replace(new, TOKEN_FILE)
    _token.update(value=reply["access_token"],
                  until=time.time() + int(reply.get("expires_in", 3600)) - 120)


def outlook_sign_in(show=print):
    """Sign in once, in any browser. The app never sees your password."""
    start = microsoft("devicecode", scope=SCOPE)
    if "device_code" not in start:
        raise MailError("Microsoft refused OUTLOOK_CLIENT_ID: " + reason_in(start))
    show(f"Open {start['verification_uri']} and enter the code {start['user_code']}")
    wait, end = int(start.get("interval", 5)), time.time() + int(start.get("expires_in", 900))
    while time.time() < end:
        time.sleep(wait)
        reply = microsoft("token", device_code=start["device_code"],
                          grant_type="urn:ietf:params:oauth:grant-type:device_code")
        if "access_token" in reply:
            with _token_lock:
                keep_token(reply)
            return
        if reply.get("error") == "slow_down":
            wait += 5
        elif reply.get("error") != "authorization_pending":
            raise MailError("The sign-in did not finish: " + reason_in(reply))
    raise MailError("The code has expired. Run gatelet mail again")


def reason_in(reply):
    return str(reply.get("error_description") or reply.get("error")).splitlines()[0]


def outlook_token():
    with _token_lock:
        if _token["value"] and time.time() < _token["until"]:
            return _token["value"]
        file = Path(TOKEN_FILE)
        if not file.is_file():
            raise MailError("Sign in to Outlook first. Run: gatelet mail")
        reply = microsoft("token", grant_type="refresh_token", scope=SCOPE,
                          refresh_token=file.read_text().strip())
        if "access_token" not in reply:
            logger.error("Outlook sign-in: %s", reason_in(reply))
            raise MailError("The Outlook sign-in has ended. Run: gatelet mail --login")
        keep_token(reply)
        return _token["value"]


def outlook_read(count, unread):
    query = {"$top": count, "$orderby": "receivedDateTime desc",
             "$select": "id,from,toRecipients,subject,receivedDateTime,body,hasAttachments"}
    if unread:  # Outlook wants the sorted field in the filter too
        query["$filter"] = "receivedDateTime ge 1970-01-01T00:00:00Z and isRead eq false"
    found = call("Outlook", "GET", f"{GRAPH}/mailFolders/inbox/messages?{urlencode(query)}",
                 outlook_token(), headers={"Prefer": 'outlook.body-content-type="text"'})

    def show(person):
        person = (person or {}).get("emailAddress") or {}
        name, address = person.get("name"), person.get("address") or ""
        return f"{name} <{address}>" if name and name != address else address

    messages = []
    for item in found.get("value", []):
        body = item.get("body") or {}
        text = body.get("content") or ""
        messages.append({
            "id": item["id"], "from": show(item.get("from")),
            "to": ", ".join(show(person) for person in item.get("toRecipients") or []),
            "subject": item.get("subject") or "", "date": item.get("receivedDateTime") or "",
            "text": plain(text) if body.get("contentType") == "html" else text.strip(),
            "has_attachments": bool(item.get("hasAttachments")),
        })
    return messages


def outlook_send(to, subject, text, html_text, reply_to):
    def people(addresses):
        return [{"emailAddress": {"address": address}} for address in addresses]

    message = {"subject": subject, "toRecipients": people(to),
               "body": {"contentType": "HTML" if html_text else "Text",
                        "content": html_text or text}}
    if reply_to:
        message["replyTo"] = people([reply_to])
    call("Outlook", "POST", f"{GRAPH}/sendMail", outlook_token(), {"message": message})


# What your app calls

def run(function, *args):
    try:
        return function(*args)
    except (OSError, ValueError, KeyError, imaplib.IMAP4.error, smtplib.SMTPException) as error:
        logger.exception("Mail failed")
        raise MailError(f"The mail service did not answer as expected: "
                        f"{type(error).__name__}. The log has the details") from error


def read(count=10, unread=False):
    """The newest messages in the inbox, newest first. They are not marked as read."""
    count = min(max(int(count), 1), MAX_MESSAGES)
    reader = {"outlook": outlook_read, "resend": resend_read}.get(provider(), imap_read)
    return run(reader, count, unread)


def check_address(value):
    if not re.fullmatch(r"[^\s@<>()\[\],;:\\\"]+@[^\s@<>()\[\],;:\\\"]+", value):
        raise MailError(f"{value!r} is not a mail address")
    return value


def send(to, subject, text, html=None, reply_to=None):
    """Send one message. `to` is an address, or a list of up to 50."""
    addresses = [check_address(one.strip()) for one in ([to] if isinstance(to, str) else to)]
    if not 1 <= len(addresses) <= MAX_MESSAGES:
        raise MailError(f"Send to 1 to {MAX_MESSAGES} addresses at a time")
    if re.search(r"[\r\n]", subject):  # would let a visitor add their own mail headers
        raise MailError("The subject must be one line")
    if reply_to:
        check_address(reply_to)
    sender = {"outlook": outlook_send, "resend": resend_send}.get(provider(), smtp_send)
    run(sender, addresses, subject, text, html, reply_to)
