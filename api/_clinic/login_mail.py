"""Send one short-lived sign-in code to an administrator's registered mailbox."""
import re
import smtplib
import ssl
from contextlib import closing
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate, make_msgid

import auth


class Unavailable(Exception):
    """The caller must discard the challenge if delivery was not confirmed."""


def _message(sender, recipient, code):
    clinic = 'Stomatologie Ambrožovi'
    title = 'Ověření přihlášení do portálu kliniky'
    instruction = 'Pro dokončení přihlášení zadejte na portálu tento jednorázový kód.'
    validity = 'Kód platí 5 minut. Nikomu ho nesdělujte.'
    warning = 'Pokud jste se nepřihlašovali, kód nepoužívejte a kontaktujte správce portálu.'
    msg = EmailMessage(policy=SMTP)
    msg['From'] = Address(clinic, addr_spec=sender)
    msg['To'] = Address(addr_spec=recipient)
    msg['Subject'] = title
    msg['Date'] = formatdate(localtime=True)
    msg['Message-ID'] = make_msgid(domain=sender.split('@')[1])
    msg['Auto-Submitted'] = 'auto-generated'
    msg.set_content(f'{clinic} · {title}\n\n{instruction}\n\n{code}\n\n{validity}\n\n{warning}',
                    charset='utf-8', cte='base64')
    # Keep the six digits contiguous for copy/paste and one-time-code autofill.
    msg.add_alternative(f"""<!doctype html>
<html lang="cs"><body style="margin:0;padding:20px;background:#f6f1e8">
<div style="max-width:480px;margin:auto;padding:24px;background:#fff;border-top:4px solid #a68554;
            color:#302f2e;font:16px/1.5 Arial,sans-serif">
<strong style="color:#78592e">{clinic}</strong>
<h1 style="font-size:22px;line-height:1.3">{title}</h1>
<p>{instruction}</p>
<p style="text-align:center;background:#f6f1e8;color:#78592e;padding:12px 0;
          font:bold 32px/1.3 monospace;letter-spacing:4px">{code}</p>
<p>{validity}</p>
<p style="border-top:1px solid #e6dfd3;padding-top:16px;color:#6d6a64;font-size:14px">{warning}</p>
</div></body></html>""", subtype='html', charset='utf-8', cte='base64')
    return msg.as_bytes()


def _expect(reply, status):
    received, _ = reply
    if received != status:
        raise Unavailable()


def _deliver(cfg, recipient, code):
    if not isinstance(code, str) or not re.fullmatch('[0-9]{6}', code):
        raise Unavailable()
    target, sender = auth._email(recipient), auth._email(cfg['sender'])
    mode, host, port = cfg['security'], cfg['smtp_host'], cfg['smtp_port']
    login, password = cfg['login'], cfg['password']
    if isinstance(port, str) and re.fullmatch('[0-9]{1,5}', port):
        port = int(port)
    if (mode not in ('ssl', 'starttls') or type(port) is not int or not 0 < port < 65536
            or not all(isinstance(s, str) and s.strip() and s.isprintable()
                       for s in (host, login, password)) or re.search(r'\s', host)):
        raise Unavailable()
    wire = _message(sender, target, code)
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if mode == 'ssl':
        smtp = smtplib.SMTP_SSL(host, port, timeout=9, context=context)
    else:
        smtp = smtplib.SMTP(host, port, timeout=9)
    with closing(smtp):
        if mode == 'starttls':
            _expect(smtp.ehlo(), 250)
            _expect(smtp.starttls(context=context), 220)
        _expect(smtp.ehlo(), 250)
        _expect(smtp.login(login, password), 235)
        # A fresh envelope with exactly one RCPT, independent of report settings.
        _expect(smtp.mail(sender), 250)
        _expect(smtp.rcpt(target), 250)
        _expect(smtp.data(wire), 250)


def send(cfg, recipient, code):
    """Accept only the account email supplied by the server. Never retry DATA."""
    try:
        return _deliver(cfg, recipient, code)
    except Exception:
        # Even the SMTP exception text can echo credentials or message contents.
        # Raise outside the handler so it is absent from the exception chain.
        pass
    raise Unavailable('Odeslání ověřovacího kódu se nepodařilo potvrdit.')
