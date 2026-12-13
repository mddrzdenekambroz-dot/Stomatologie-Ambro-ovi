"""One private lunch reminder, sent by the portal queue. No attendance recipients."""
import hashlib
import re
import smtplib
import ssl
from contextlib import suppress
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
from urllib.parse import urlsplit

from auth import _email


def _link(url):
    if isinstance(url, str) and re.fullmatch(r'https://[A-Za-z0-9.:\[\]-]+/#obedy', url):
        with suppress(ValueError):
            parsed = urlsplit(url)
            if parsed.hostname and parsed.port != 0 and not parsed.netloc.endswith(':'):
                return '\n\nObědy na portálu kliniky\n' + url
    return ''


def send_lunch(cfg, recipient, title, body, url, key):
    """The queue supplies the approved account address and a unique stable key."""
    smtp = None
    data_started = False
    try:
        mode = cfg['security']
        host, port = cfg['smtp_host'], int(cfg['smtp_port'])
        if (mode not in ('ssl', 'starttls') or not host or not 0 < port < 65536
                or not cfg['login'] or not cfg['password'] or not key
                or not title.strip() or not title.isprintable() or not body.strip()):
            return 'failed'
        sender, target = _email(cfg['sender']), _email(recipient)
        digest = hashlib.sha256(str(key).encode('utf-8')).hexdigest()[:40]
        msg = EmailMessage(policy=SMTP)
        msg['From'], msg['To'] = Address(addr_spec=sender), Address(addr_spec=target)
        msg['Subject'] = title
        if msg['Subject'] != title:  # Reject pre-encoded header words.
            return 'failed'
        msg['Date'] = formatdate(localtime=True)
        msg['Message-ID'] = f'<lunch.{digest}@{sender.split("@")[1]}>'
        msg.set_content(body.rstrip() + _link(url), charset='utf-8', cte='base64')
        wire = msg.as_bytes()

        def expect(reply, allowed):
            if reply[0] not in allowed:
                raise smtplib.SMTPResponseException(reply[0], b'')

        context = ssl.create_default_context()
        if mode == 'ssl':
            smtp = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
        else:
            smtp = smtplib.SMTP(host, port, timeout=20)
            expect(smtp.ehlo(), (250,))
            expect(smtp.starttls(context=context), (220,))
        expect(smtp.ehlo(), (250,))
        expect(smtp.login(cfg['login'], cfg['password']), (235, 503))
        expect(smtp.mail(sender), (250,))
        expect(smtp.rcpt(target), (250, 251))
        # If the server drops the connection during DATA, acceptance is unknown.
        data_started = True
        return 'ok' if smtp.data(wire)[0] == 250 else 'failed'
    except smtplib.SMTPResponseException as exc:
        return 'retry' if not data_started and 400 <= exc.smtp_code < 500 else 'failed'
    except smtplib.SMTPServerDisconnected:
        return 'failed' if data_started else 'retry'
    except (ssl.SSLError, smtplib.SMTPException):
        return 'failed'
    except OSError:
        return 'failed' if data_started else 'retry'
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return 'failed'
    finally:
        if smtp is not None:
            with suppress(OSError):
                smtp.close()
