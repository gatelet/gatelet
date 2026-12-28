"""Mail. No test reaches a real mail service: small local stand-ins answer instead."""
import asyncio
import contextlib
import email
import imaplib
import io
import json
import os
import re
import smtplib
import socketserver
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from gatelet import App, cli, mail, make_token

SIMPLE = ("From: Asha <asha@example.com>\r\nTo: me@example.com\r\nSubject: =?utf-8?b?4K6V?=\r\n"
          "Date: Mon, 28 Dec 2026 09:00:00 +0530\r\n\r\nHello\r\n").encode()
WITH_FILE = (b'From: b@example.com\r\nSubject: File\r\nMIME-Version: 1.0\r\n'
             b'Content-Type: multipart/mixed; boundary="x"\r\n\r\n--x\r\n'
             b'Content-Type: text/html; charset=utf-8\r\n\r\n'
             b'<style>p{}</style><p>One &amp; two</p><script>bad()</script><p>Three</p>\r\n--x\r\n'
             b'Content-Type: application/pdf\r\nContent-Disposition: attachment; '
             b'filename="a.pdf"\r\n\r\nPDF\r\n--x--\r\n')


class FakeImap(socketserver.StreamRequestHandler):
    def handle(self):
        def say(line):
            self.wfile.write(line + b"\r\n")

        say(b"* OK ready")
        for line in self.rfile:
            tag, command = line.strip().split(b" ", 1)
            self.server.lines.append(command.decode())
            word = command.split()[0].upper()
            if word == b"CAPABILITY":
                say(b"* CAPABILITY IMAP4REV1")
            elif word == b"LOGIN" and b"wrong" in command:
                say(tag + b" NO [AUTHENTICATIONFAILED] no")
                continue
            elif word == b"EXAMINE":
                say(b"* %d EXISTS" % len(self.server.messages))
            elif word == b"SEARCH":
                say(b"* SEARCH 2")
            elif word == b"FETCH":
                first, _, last = command.split()[1].partition(b":")
                for number in range(int(first), int(last or first) + 1):
                    data = self.server.messages[number - 1]
                    say(b"* %d FETCH (UID %d BODY[]<0> {%d}" % (number, number + 70, len(data)))
                    self.wfile.write(data)
                    say(b")")
            elif word == b"LOGOUT":
                say(b"* BYE")
            say(tag + b" OK done")


class FakeSmtp(socketserver.StreamRequestHandler):
    def handle(self):
        def say(line):
            self.wfile.write(line + b"\r\n")

        say(b"220 ready")
        for line in self.rfile:
            word = line.split()[0].upper()
            if word == b"EHLO":
                say(b"250-me\r\n250 AUTH PLAIN")
            elif word == b"AUTH":
                say(b"235 ok")
            elif word == b"DATA":
                say(b"354 go")
                data = b""
                while not data.endswith(b"\r\n.\r\n"):
                    data += self.rfile.readline()
                self.server.lines.append(data[:-3])
                say(b"250 ok")
            elif word == b"QUIT":
                say(b"221 bye")
                return
            else:
                say(b"250 ok")


class MailTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in list(os.environ):
            if name.startswith(("MAIL_", "OUTLOOK_", "RESEND_")):
                del os.environ[name]

    def settings(self, **values):
        os.environ.update(values)

    def serve(self, handler, messages=()):
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        server.lines, server.messages = [], list(messages)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server


class MailboxTests(MailTest):
    def setUp(self):
        super().setUp()
        self.settings(MAIL_PROVIDER="imap", MAIL_ADDRESS="me@example.com", MAIL_PASSWORD="secret",
                      MAIL_IMAP_HOST="127.0.0.1", MAIL_SMTP_HOST="127.0.0.1")

    def imap(self, *messages):
        server = self.serve(FakeImap, messages)
        self.settings(MAIL_IMAP_PORT=str(server.server_address[1]))
        plain = lambda host, port, ssl_context, timeout: imaplib.IMAP4(host, port, timeout)
        patch = mock.patch("imaplib.IMAP4_SSL", plain)
        patch.start()
        self.addCleanup(patch.stop)
        return server

    def test_read_newest_first(self):
        server = self.imap(b"old", SIMPLE, WITH_FILE)
        first, second = mail.read(2)
        self.assertEqual((first["id"], first["text"], first["has_attachments"]),
                         ("73", "One & two\nThree", True))
        self.assertEqual(second, {
            "id": "72", "from": "Asha <asha@example.com>", "to": "me@example.com",
            "subject": "க", "date": "2026-12-28T09:00:00+05:30", "text": "Hello",
            "has_attachments": False,
        })
        self.assertIn("EXAMINE INBOX", server.lines)  # read only
        self.assertTrue(any("BODY.PEEK" in line for line in server.lines))

    def test_unread(self):
        self.imap(b"old", SIMPLE, WITH_FILE)
        self.assertEqual([message["id"] for message in mail.read(unread=True)], ["72"])

    def test_empty_inbox_and_wrong_password(self):
        self.imap()
        self.assertEqual(mail.read(), [])
        self.settings(MAIL_PASSWORD="wrong")
        with self.assertRaisesRegex(mail.MailError, "refused MAIL_ADDRESS"):
            mail.read()

    def test_strange_mail_does_not_stop_the_others(self):
        for data in (b"", b"\xff\xfe\x00", b"Content-Type: text/plain; charset=nope\r\n\r\nHi",
                     b"Date: soon\r\nFrom: <<>>,\r\n\r\nHi", b"To: \r\nSubject: a\r\n b\r\n\r\n",
                     WITH_FILE[:180]):
            self.assertEqual(mail.parse("1", data)["id"], "1", data)

    def test_send(self):
        server = self.serve(FakeSmtp)
        self.settings(MAIL_SMTP_PORT="465")
        port = server.server_address[1]
        with mock.patch("smtplib.SMTP_SSL",
                        lambda host, _, timeout, context: smtplib.SMTP(host, port)):
            mail.send(["a@example.com", "b@example.com"], "Hi க", "Text", "<b>Text</b>",
                      "reply@example.com")
        sent = email.message_from_bytes(server.lines[0], policy=email.policy.default)
        self.assertEqual((sent["to"], sent["subject"], sent["reply-to"]),
                         ("a@example.com, b@example.com", "Hi க", "reply@example.com"))
        self.assertEqual(sent.get_body(("html",)).get_content().strip(), "<b>Text</b>")

    def test_no_password_without_encryption(self):
        server = self.serve(FakeSmtp)  # offers no STARTTLS
        self.settings(MAIL_SMTP_PORT=str(server.server_address[1]))
        with self.assertLogs("gatelet", "ERROR"), self.assertRaises(mail.MailError):
            mail.send("a@example.com", "Hi", "Text")
        self.assertEqual(server.lines, [])

    def test_visitors_cannot_add_headers_or_addresses(self):
        for to, subject in (("a@example.com\r\nBcc: x@example.com", "Hi"),
                            ("a@example.com, b@example.com", "Hi"), ("nobody", "Hi"),
                            ("a@example.com", "Hi\nBcc: x@example.com"), ([], "Hi"),
                            (["a@example.com"] * 51, "Hi")):
            with self.subTest(to), self.assertRaises(mail.MailError):
                mail.send(to, subject, "Text")

    def test_mail_apps_by_name(self):
        for name in ("MAIL_IMAP_HOST", "MAIL_SMTP_HOST"):
            del os.environ[name]
        for name, reading, sending, users in (
            ("gmail", ("imap.gmail.com", 993), ("smtp.gmail.com", 465), ["me@example.com"] * 2),
            ("icloud", ("imap.mail.me.com", 993), ("smtp.mail.me.com", 587),
             ["me", "me@example.com"]),
        ):
            self.settings(MAIL_PROVIDER=name)
            self.assertEqual((mail.server("IMAP"), mail.server("SMTP")), (reading, sending))
            self.assertEqual([mail.account(kind)[1] for kind in ("IMAP", "SMTP")], users)

        self.settings(MAIL_PROVIDER="zoho", MAIL_IMAP_HOST="imap.zoho.in", MAIL_USER="other")
        self.assertEqual(mail.server("IMAP"), ("imap.zoho.in", 993))
        self.assertEqual(mail.account("SMTP")[:2], ("me@example.com", "other"))

        del os.environ["MAIL_IMAP_HOST"]
        self.settings(MAIL_PROVIDER="sendgrid")
        self.assertEqual(mail.account("SMTP")[1], "apikey")
        with self.assertRaisesRegex(mail.MailError, "no inbox"):
            mail.read()

    def test_settings_are_explained(self):
        for name, value, words in (("MAIL_PROVIDER", "hotmale", "For any other mail app use imap"),
                                   ("MAIL_IMAP_HOST", "", "Set MAIL_IMAP_HOST"),
                                   ("MAIL_IMAP_PORT", "x", "must be a number"),
                                   ("MAIL_PASSWORD", "", "Set MAIL_PASSWORD")):
            with self.subTest(name), mock.patch.dict(os.environ, {name: value}):
                with self.assertRaisesRegex(mail.MailError, words):
                    mail.read()


class WebMailTests(MailTest):
    """Outlook and Resend, with a function in place of urlopen."""

    def setUp(self):
        super().setUp()
        self.calls, self.answers = [], {}
        mail._token.update(value=None, until=0)
        for patch in (mock.patch("gatelet.mail.urlopen", self.answer),
                      mock.patch("gatelet.mail.time.sleep")):
            patch.start()
            self.addCleanup(patch.stop)

    def answer(self, request, timeout):
        self.calls.append(request)
        path = urlsplit(request.full_url).path
        reply = self.answers[path]
        if isinstance(reply, list):
            reply = reply.pop(0)
        if isinstance(reply, int):
            raise HTTPError(request.full_url, reply, "", {}, io.BytesIO(b'{"message": "why"}'))
        if "error" in reply:
            data = io.BytesIO(json.dumps(reply).encode())
            raise HTTPError(request.full_url, 400, "", {}, data)
        return contextlib.closing(io.BytesIO(json.dumps(reply).encode()))

    def test_resend(self):
        self.settings(MAIL_PROVIDER="resend", MAIL_ADDRESS="me@shop.com", RESEND_API_KEY="re_1")
        self.answers = {
            "/emails/receiving": {"data": [{"id": "e1"}]},
            "/emails/receiving/e1": [429, {
                "from": "a@example.com", "to": ["me@shop.com"], "subject": "Hi", "text": None,
                "html": "<p>Hello</p>", "created_at": "2026-12-28", "attachments": [],
            }],
            "/emails": {"id": "1"},
        }
        self.assertEqual(mail.read(3), [{
            "id": "e1", "from": "a@example.com", "to": "me@shop.com", "subject": "Hi",
            "date": "2026-12-28", "text": "Hello", "has_attachments": False,
        }])
        mail.send("a@example.com", "Hi", "Text", reply_to="b@example.com")
        self.assertEqual(json.loads(self.calls[-1].data), {
            "from": "me@shop.com", "to": ["a@example.com"], "subject": "Hi", "text": "Text",
            "reply_to": "b@example.com",
        })
        self.assertEqual(self.calls[-1].headers["Authorization"], "Bearer re_1")
        self.assertTrue(self.calls[-1].headers["User-agent"])  # Resend refuses calls without one
        with self.assertRaisesRegex(mail.MailError, "unread"):
            mail.read(unread=True)
        self.answers["/emails"] = [429]
        with self.assertLogs("gatelet", "ERROR"), self.assertRaisesRegex(mail.MailError, "many"):
            mail.send("a@example.com", "Hi", "Text")  # sending is never repeated

    def test_outlook(self):
        self.settings(MAIL_PROVIDER="outlook", OUTLOOK_CLIENT_ID="app-1")
        with self.assertRaisesRegex(mail.MailError, "gatelet mail"):
            mail.read()
        self.answers = {
            "/common/oauth2/v2.0/devicecode": {
                "device_code": "d", "user_code": "ABC", "verification_uri": "https://ms/device",
                "interval": 5, "expires_in": 900},
            "/common/oauth2/v2.0/token": [
                {"error": "authorization_pending"},
                {"access_token": "t1", "refresh_token": "r1", "expires_in": 3600},
                {"access_token": "t2", "refresh_token": "r2", "expires_in": 3600},
                {"error": "invalid_grant", "error_description": "ended\r\nmore"}],
            "/v1.0/me/mailFolders/inbox/messages": {"value": [{
                "id": "m1", "from": {"emailAddress": {"name": "Asha", "address": "a@example.com"}},
                "toRecipients": [], "subject": "Hi", "receivedDateTime": "2026-12-28T03:00:00Z",
                "body": {"contentType": "html", "content": "<p>Hello</p>"},
                "hasAttachments": True}]},
            "/v1.0/me/sendMail": {},
        }
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main(["mail"])
        self.assertIn("https://ms/device and enter the code ABC", output.getvalue())
        self.assertIn("Asha <a@example.com>  Hi", output.getvalue())
        self.assertEqual(Path(".gitignore").read_text(), ".outlook-token\n")
        self.assertEqual(Path(".outlook-token").read_text(), "r1")
        if os.name == "posix":
            self.assertEqual(Path(".outlook-token").stat().st_mode & 0o777, 0o600)

        mail._token["until"] = 0  # an hour later
        self.assertEqual(mail.read(1, unread=True)[0]["text"], "Hello")
        self.assertEqual(Path(".outlook-token").read_text(), "r2")
        query = parse_qs(urlsplit(self.calls[-1].full_url).query)
        self.assertEqual((query["$top"], self.calls[-1].headers["Authorization"]),
                         (["1"], "Bearer t2"))
        self.assertIn("isRead eq false", query["$filter"][0])
        mail.send("a@example.com", "Hi", "Text")
        sent = json.loads(self.calls[-1].data)["message"]
        self.assertEqual(sent["toRecipients"], [{"emailAddress": {"address": "a@example.com"}}])

        mail._token["until"] = 0
        with self.assertLogs("gatelet", "ERROR"), self.assertRaisesRegex(mail.MailError, "--login"):
            mail.read()


class MailApiTests(MailTest):
    def test_add_mail_needs_a_login(self):
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["new", "."])
            cli.main(["add", "mail"])
        routes = Path("app/routes.py").read_text()
        self.assertEqual(len(re.findall(r'^    app\..*"/mail", login=True', routes, re.M)), 2)
        self.assertRegex(Path(".env").read_text(), "(?m)^MAIL_PROVIDER=gmail$")

        space = {}
        exec(Path("app/controllers/mail_controller.py").read_text(), space)
        self.settings(SECRET_KEY="k" * 32)
        app = App()
        app.get("/mail", login=True)(space["index"])
        app.post("/mail", login=True)(space["send"])

        def get(headers):
            return asyncio.run(app.respond("GET", "/mail", "", headers))

        self.assertEqual(get({})[0], 401)
        headers = {"authorization": f"Bearer {make_token('me')}"}
        self.assertIn(b"Set MAIL_ADDRESS", get(headers)[2])
        with mock.patch("gatelet.mail.read", return_value=[{"id": "1"}]):
            self.assertEqual(json.loads(get(headers)[2]), {"messages": [{"id": "1"}]})


if __name__ == "__main__":
    unittest.main()
