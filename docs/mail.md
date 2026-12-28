## Start

With [Gatelet](https://gatelet.github.io/), a small Python web framework, your app can read and send mail with Gmail, Outlook, Yahoo, iCloud, Zoho, Resend and any other mail app that has IMAP and SMTP, which most do. No extra package is needed.

```bash
pip install gatelet
gatelet new myapp
cd myapp
gatelet add mail
```

This adds the settings to `.env`, and an API at `/mail`. Fill in the settings for your account, as shown below. Then try them:

```bash
gatelet mail                      # shows your 5 newest messages
gatelet mail --to you@example.com # sends a test message
```

## In your code

```python
from gatelet import mail

for message in mail.read(count=10, unread=True):
    print(message["from"], message["subject"], message["text"])

mail.send("asha@example.com", "Your order", "It is on its way.")
```

- `mail.read()` returns the newest messages first, at most 50. Each has `id`, `from`, `to`, `subject`, `date`, `text` and `has_attachments`. Reading does not mark them as read.
- `mail.send()` also takes a list of up to 50 addresses, `html="..."` and `reply_to="..."`. Everyone in the list can see the other addresses.
- Both raise `mail.MailError` when a setting is wrong or the service refuses. In `async def`, use `await asyncio.to_thread(mail.read)`.

## Gmail

```ini
MAIL_PROVIDER=gmail
MAIL_ADDRESS=you@gmail.com
MAIL_PASSWORD=your-app-password
```

Your normal password does not work. Turn on 2-Step Verification, then make an app password at <https://myaccount.google.com/apppasswords>. Google does not offer app passwords for most work and school accounts.

## Outlook

Microsoft has no password sign-in for apps, so you register your app once:

1. Open **App registrations** at <https://entra.microsoft.com> and choose **New registration**. Allow personal Microsoft accounts as well.
2. Copy the **Application (client) ID** into `.env`.
3. Under **Authentication**, set **Allow public client flows** to **Yes**.

```ini
MAIL_PROVIDER=outlook
OUTLOOK_CLIENT_ID=your-client-id
```

Run `gatelet mail`. It shows an address and a code. Open the address, enter the code and allow access. Gatelet keeps the sign-in in a file named `.outlook-token`, which gives access to the mailbox, so never share it or put it in Git. Your server needs its own sign-in. If the sign-in ends, run `gatelet mail --login`. Some companies must approve the app first, or need their own `OUTLOOK_TENANT`.

## Resend

```ini
MAIL_PROVIDER=resend
MAIL_ADDRESS=hello@your-domain.com
RESEND_API_KEY=your-key
```

`MAIL_ADDRESS` must be on a domain you verified at Resend. To read mail, turn on receiving for the domain there. Resend does not keep track of unread mail, so `unread=True` gives an error.

## Yahoo, iCloud, Zoho and others

For these, you need only three settings:

```ini
MAIL_PROVIDER=yahoo
MAIL_ADDRESS=you@yahoo.com
MAIL_PASSWORD=your-app-password
```

| `MAIL_PROVIDER` | Reads | Sends | `MAIL_PASSWORD` |
|---|---|---|---|
| `yahoo`, `icloud`, `aol`, `fastmail` | yes | yes | An app password from your account's security page |
| `zoho`, `yandex` | yes | yes | An app password. Turn on IMAP in the mail settings first |
| `gmx` | yes | yes | Your password. Turn on IMAP in the mail settings first |
| `sendgrid` | no | yes | Your API key |
| `mailgun`, `brevo` | no | yes | The SMTP password or key, with its user name in `MAIL_USER` |

Some mail apps use other servers in some countries or for your own domain. Then add the servers they show you. For a Zoho account in India, for example:

```ini
MAIL_IMAP_HOST=imap.zoho.in
MAIL_SMTP_HOST=smtp.zoho.in
```

## Any other mail app

```ini
MAIL_PROVIDER=imap
MAIL_ADDRESS=you@example.com
MAIL_PASSWORD=your-password
MAIL_IMAP_HOST=imap.example.com
MAIL_SMTP_HOST=smtp.example.com
```

Search your mail app's help for "IMAP and SMTP settings" to find the server names. This also covers a company's own mail server and mail from a web host. If sending uses port 587, set `MAIL_SMTP_PORT=587`. If you sign in with a user name that is not your address, set `MAIL_USER`. To send only, leave out `MAIL_IMAP_HOST`. The connection is always encrypted.

A mail app without IMAP cannot be used. Proton Mail is one example: it needs a paid extra program on your computer, which does not work with Gatelet.

## The /mail API

`GET /mail` reads and `POST /mail` sends. Both need a login, because without one anyone who opens the app could read your mail and send as you. To try them in `/docs`, make a token in your project folder, then click **Authorize** and paste it:

```bash
python -c "from gatelet import make_token; print(make_token('me'))"
```

Every user who can log in shares this one mailbox. If your app has sign-ups, check the user in `mail_controller.py`.

## Let AI answer mail

Together with an [orchestration](https://gatelet.github.io/ai.html) named `support` in `prompt.py`:

```python
from gatelet import ai, mail

for message in mail.read(count=5, unread=True):
    draft = ai.run("support", message["text"] or message["subject"])["answer"]
    print(message["from"], draft)
```

Read each draft before you send it. Anyone can write to you, also to trick the AI.

Not built in yet: opening or sending attachments, other folders, and marking or deleting mail.

The mail services were tested with local stand-in servers, not with real accounts yet. If one fails, please [open an issue](https://github.com/gatelet/gatelet/issues).
