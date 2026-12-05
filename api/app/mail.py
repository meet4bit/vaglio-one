"""E-maile VAGLIO wysyłane przez Resend, w identyfikacji wizualnej marki (DESIGN.md).

Szablony są w kodzie, bo klucz Resend ma tylko prawo wysyłki (bez zarządzania szablonami w panelu).
Układ tabelaryczny ze stylami inline działa w Gmailu, Outlooku i Apple Mail; fonty marki (Gloock,
Hanken Grotesk) mają bezpieczne zamienniki, bo większość programów pocztowych nie ładuje fontów z sieci.

Bez RESEND_API_KEY wiadomość trafia tylko do logu (lokalnie i w testach nic nie wychodzi).
Podgląd wszystkich szablonów w przeglądarce: python -m app.mail preview /tmp/vaglio-mail
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from html import escape
from urllib.parse import urlsplit

from app.config import settings

log = logging.getLogger("vaglio.mail")

# Kolory z DESIGN.md
INK = "#2A1F4D"
VIOLET = "#5639C2"
INK_SOFT = "#4A4066"
PAPER = "#F5F2FA"
LAVENDER = "#E9E1FF"
MINT = "#D3F2E1"
PASS_GREEN = "#1E7A4A"
CORAL = "#B4232F"
RULE = "#D9D0EE"
CARD_RULE = "#CFC4EA"

SERIF = "Gloock, Georgia, 'Times New Roman', serif"
SANS = "'Hanken Grotesk', -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "'Martian Mono', 'IBM Plex Mono', Menlo, Consolas, monospace"



def _site() -> str:
    """Strona operatora w stopce (SITE_URL), a bez niej adres aplikacji."""
    return (settings.site_url or settings.app_url).rstrip("/")


def _host(url: str) -> str:
    return escape(urlsplit(url).netloc or url)


def _contact(pl: bool) -> str:
    """Zdanie o kontakcie z operatorem; puste, gdy nie ustawiono MAIL_REPLY_TO."""
    if not settings.mail_reply_to:
        return ""
    return (" Napisz na " if pl else " Contact ") + escape(settings.mail_reply_to) + "."


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    html: str
    text: str
    tag: str


# --- Układ ------------------------------------------------------------------------------------

def _button(label: str, href: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 8px">'
        f'<tr><td style="border-radius:10px;background:{VIOLET}">'
        f'<a href="{escape(href, quote=True)}" style="display:inline-block;padding:14px 26px;font-family:{SANS};'
        f'font-size:15px;font-weight:600;color:#FFFFFF;text-decoration:none;border-radius:10px">{escape(label)}</a>'
        f"</td></tr></table>"
    )


def _rows(rows: list[tuple[str, str]]) -> str:
    """Tabela „etykieta: wartość” jak karta w aplikacji (wartości są escapowane)."""
    body = "".join(
        f'<tr><td style="padding:10px 14px;border-top:1px solid {RULE};font-family:{SANS};font-size:13px;'
        f'color:{INK_SOFT};width:38%;vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:10px 14px;border-top:1px solid {RULE};font-family:{SANS};font-size:14px;'
        f'color:{INK};font-weight:600;vertical-align:top">{escape(v)}</td></tr>'
        for k, v in rows
    )
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:20px 0 4px;border:1px solid {CARD_RULE};border-radius:12px;border-collapse:separate;'
        f'background:#FFFFFF">{body}</table>'
    )


def _p(text: str, *, muted: bool = False, size: int = 16) -> str:
    color = INK_SOFT if muted else INK
    return f'<p style="margin:0 0 14px;font-family:{SANS};font-size:{size}px;line-height:1.6;color:{color}">{text}</p>'


def _layout(*, lang: str, preheader: str, serial: str, title: str, body: str, footer_note: str) -> str:
    """Wspólna rama: papier w tle, karta z „numerem seryjnym” jak na landingu, stopka wydawcy."""
    site = _site()
    privacy_label = "Polityka prywatności" if lang == "pl" else "Privacy policy"
    privacy = ""
    if settings.site_url:
        url = f"{site}/polityka-prywatnosci" if lang == "pl" else f"{site}/en/privacy-policy"
        privacy = f'<a href="{escape(url, quote=True)}" style="color:{VIOLET};text-decoration:none">{privacy_label}</a>'
    operator = " · ".join(x for x in (escape(settings.mail_operator), privacy) if x)
    tagline = "Rejestr, ryzyko i walidacja systemów AI" if lang == "pl" else "AI system register, risk and validation"
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background:{PAPER};-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{PAPER}">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{PAPER}">
<tr><td align="center" style="padding:32px 16px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px">
    <tr><td style="padding:0 4px 18px">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
        <td style="font-family:{SERIF};font-size:26px;letter-spacing:.06em;color:{INK}">VAGLIO<span style="color:{VIOLET}">.</span></td>
        <td align="right" style="font-family:{MONO};font-size:11px;letter-spacing:.08em;color:{CORAL}">{escape(serial)}</td>
      </tr></table>
    </td></tr>
    <tr><td style="background:#FFFFFF;border:1px solid {CARD_RULE};border-radius:18px;padding:36px 36px 28px">
      <div style="height:4px;width:56px;border-radius:2px;background:{VIOLET};margin:0 0 22px"></div>
      <h1 style="margin:0 0 18px;font-family:{SERIF};font-weight:400;font-size:30px;line-height:1.2;color:{INK}">{escape(title)}</h1>
      {body}
    </td></tr>
    <tr><td style="padding:22px 8px 0;font-family:{SANS};font-size:12px;line-height:1.6;color:{INK_SOFT}">
      {footer_note}<br>
      <span style="color:{INK}">VAGLIO</span> · {escape(tagline)} · <a href="{escape(site, quote=True)}" style="color:{VIOLET};text-decoration:none">{_host(site)}</a><br>
      {operator}
    </td></tr>
  </table>
</td></tr>
</table>
</body>
</html>"""


# --- Szablony ---------------------------------------------------------------------------------

def user_invitation(*, to: str, inviter: str, organisation: str, role: str, link: str, lang: str) -> Mail:
    """Zaproszenie do organizacji w VAGLIO z linkiem do ustawienia hasła (link generuje Firebase Admin)."""
    lang = "en" if lang == "en" else "pl"
    if lang == "pl":
        title = f"Zaproszenie do {organisation} w VAGLIO"
        pre = f"{inviter} zaprasza Cię do pracy w VAGLIO."
        body = (
            _p(f"<strong>{escape(inviter)}</strong> zaprasza Cię do organizacji <strong>{escape(organisation)}</strong> w VAGLIO.")
            + _rows([("Organizacja", organisation), ("Rola", role), ("Login", to)])
            + _button("Ustaw hasło i zaloguj się", link)
            + _p("Link jest jednorazowy i działa przez godzinę. Po ustawieniu hasła dodasz drugi składnik logowania: kod z aplikacji uwierzytelniającej. "
                 "Gdy link wygaśnie, na stronie logowania wybierz „Nie pamiętasz hasła” i wpisz ten adres. "
                 "Jeśli nie spodziewałeś się zaproszenia, zignoruj tę wiadomość.", muted=True, size=13)
        )
        note = "Wiadomość wysłana na prośbę administratora Twojej organizacji w VAGLIO."
    else:
        title = f"Invitation to {organisation} on VAGLIO"
        pre = f"{inviter} has invited you to VAGLIO."
        body = (
            _p(f"<strong>{escape(inviter)}</strong> has invited you to <strong>{escape(organisation)}</strong> on VAGLIO.")
            + _rows([("Organisation", organisation), ("Role", role), ("Login", to)])
            + _button("Set your password and sign in", link)
            + _p("The link can be used once and works for one hour. After setting your password you will add a second factor: a code from an authenticator app. "
                 "If the link expires, choose “Forgot password” on the sign-in page and enter this address. "
                 "If you weren't expecting this invitation, ignore this email.", muted=True, size=13)
        )
        note = "Sent at the request of your organisation's VAGLIO administrator."
    html = _layout(lang=lang, preheader=pre, serial="ZAPROSZENIE" if lang == "pl" else "INVITATION", title=title, body=body, footer_note=note)
    text = _text(title, pre, [organisation, role, link])
    return Mail(to=to, subject=f"{title}", html=html, text=text, tag="user_invitation")


def platform_invitation(*, to: str, name: str, link: str, lang: str) -> Mail:
    """Konto w panelu operatora (PLATFORM_ORIGIN; rola vaglio-admin) z linkiem do ustawienia hasła i TOTP."""
    lang = "en" if lang == "en" else "pl"
    if lang == "pl":
        title = "Konto w panelu zespołu VAGLIO"
        pre = f"Dostęp do panelu {_host(settings.platform_origin)}: ustaw hasło i drugi składnik."
        body = (
            _p(f"Dzień dobry {escape(name)}, masz konto w panelu zespołu VAGLIO (zarządzanie organizacjami klientów i licencjami).")
            + _rows([("Panel", urlsplit(settings.platform_origin).netloc), ("Rola", "vaglio-admin"), ("Login", to)])
            + _button("Ustaw hasło i drugi składnik", link)
            + _p("Najpierw zaloguj się do Cloudflare Access kodem wysłanym na ten adres, potem ustaw hasło i dodaj kod z aplikacji "
                 "uwierzytelniającej. Link jest jednorazowy i działa przez godzinę; gdy wygaśnie, w panelu wybierz „Nie pamiętasz hasła”. "
                 "Panel nie daje dostępu do danych klientów.", muted=True, size=13)
        )
        note = "Wiadomość wewnętrzna zespołu VAGLIO. Jeśli nie spodziewałeś się jej, zgłoś to." + _contact(True)
    else:
        title = "Your VAGLIO team panel account"
        pre = f"Access to {_host(settings.platform_origin)}: set your password and second factor."
        body = (
            _p(f"Hello {escape(name)}, you have an account in the VAGLIO team panel (client organisations and licences).")
            + _rows([("Panel", urlsplit(settings.platform_origin).netloc), ("Role", "vaglio-admin"), ("Login", to)])
            + _button("Set password and second factor", link)
            + _p("First sign in to Cloudflare Access with the code sent to this address, then set your password and add an authenticator "
                 "app code. The link can be used once and works for one hour; if it expires, choose “Forgot password” in the panel. "
                 "The panel gives no access to client data.", muted=True, size=13)
        )
        note = "Internal VAGLIO team message. If you weren't expecting it, report it." + _contact(False)
    html = _layout(lang=lang, preheader=pre, serial="ZESPÓŁ" if lang == "pl" else "TEAM", title=title, body=body, footer_note=note)
    return Mail(to=to, subject=title, html=html, text=_text(title, pre, [to, link]), tag="platform_invitation")


def password_reset(*, to: str, link: str, lang: str) -> Mail:
    """Link do ustawienia nowego hasła (także dla zaproszonych, którym wygasł link z zaproszenia)."""
    lang = "en" if lang == "en" else "pl"
    if lang == "pl":
        title = "Ustaw hasło w VAGLIO"
        pre = "Link do ustawienia hasła, o który poproszono na stronie logowania."
        body = (
            _p("Ktoś poprosił o link do ustawienia hasła dla tego adresu na stronie logowania VAGLIO.")
            + _button("Ustaw hasło", link)
            + _p("Link jest jednorazowy i działa przez godzinę. Drugi składnik logowania (kod z aplikacji) się nie zmienia. "
                 "Jeśli to nie Ty, zignoruj tę wiadomość: hasło zostanie bez zmian.", muted=True, size=13)
        )
        note = f"Wiadomość wysłana automatycznie ze strony logowania {_host(settings.app_url)}."
    else:
        title = "Set your VAGLIO password"
        pre = "The password link requested on the sign-in page."
        body = (
            _p("Someone asked for a password link for this address on the VAGLIO sign-in page.")
            + _button("Set password", link)
            + _p("The link can be used once and works for one hour. Your second factor (authenticator code) does not change. "
                 "If this wasn't you, ignore this email: your password stays the same.", muted=True, size=13)
        )
        note = f"Sent automatically from the {_host(settings.app_url)} sign-in page."
    html = _layout(lang=lang, preheader=pre, serial="HASŁO" if lang == "pl" else "PASSWORD", title=title, body=body, footer_note=note)
    return Mail(to=to, subject=title, html=html, text=_text(title, pre, [link]), tag="password_reset")


# Przypomnienia o licencji (app/reminders.py). {date} to data zdarzenia (koniec, zawieszenie, ograniczenie).
LICENSE_REMINDERS = {
    "pl": {
        "before_30": ("Licencja VAGLIO kończy się za 30 dni", "Licencja Pro organizacji {org} kończy się {date}. Skontaktuj się z nami, żeby ją przedłużyć bez przerwy w pracy."),
        "before_14": ("Licencja VAGLIO kończy się za 14 dni", "Licencja Pro organizacji {org} kończy się {date}. Przedłużenie przed tą datą zachowuje pełny dostęp."),
        "before_7": ("Licencja VAGLIO kończy się za 7 dni", "Licencja Pro organizacji {org} kończy się {date}."),
        "before_1": ("Licencja VAGLIO kończy się jutro", "Licencja Pro organizacji {org} kończy się {date}."),
        "ended": ("Licencja VAGLIO wygasła", "Licencja Pro organizacji {org} wygasła. Przez miesiąc, do {date}, aplikacja działa w pełnym zakresie. Potem przejdzie w tryb tylko do odczytu."),
        "suspend_7": ("Za 7 dni VAGLIO przejdzie w tryb tylko do odczytu", "Od {date} organizacja {org} będzie mieć dostęp tylko do odczytu, dopóki licencja nie zostanie przedłużona."),
        "suspended": ("VAGLIO działa w trybie tylko do odczytu", "Licencja organizacji {org} jest zawieszona: dane można przeglądać, ale nie zmieniać. Od {date} dostępne będzie tylko zarządzanie organizacją."),
        "restrict_14": ("Za 14 dni dostęp do danych w VAGLIO zostanie ograniczony", "Od {date} w organizacji {org} dostępne będzie tylko zarządzanie osobami. Przedłużenie licencji przywraca pełny dostęp."),
        "restricted": ("Dostęp do VAGLIO jest ograniczony", "Licencja organizacji {org} wygasła ponad 3 miesiące temu. Dostępne jest tylko zarządzanie organizacją. Dane pozostają zachowane; przedłużenie licencji przywraca pełny dostęp."),
    },
    "en": {
        "before_30": ("Your VAGLIO licence ends in 30 days", "The Pro licence for {org} ends on {date}. Contact us to renew it without interruption."),
        "before_14": ("Your VAGLIO licence ends in 14 days", "The Pro licence for {org} ends on {date}. Renewing before then keeps full access."),
        "before_7": ("Your VAGLIO licence ends in 7 days", "The Pro licence for {org} ends on {date}."),
        "before_1": ("Your VAGLIO licence ends tomorrow", "The Pro licence for {org} ends on {date}."),
        "ended": ("Your VAGLIO licence has expired", "The Pro licence for {org} has expired. The application keeps full access for one month, until {date}, and then becomes read-only."),
        "suspend_7": ("VAGLIO becomes read-only in 7 days", "From {date}, {org} will have read-only access until the licence is renewed."),
        "suspended": ("VAGLIO is now read-only", "The licence for {org} is suspended: data can be viewed but not changed. From {date} only organisation management will be available."),
        "restrict_14": ("Access to data in VAGLIO will be restricted in 14 days", "From {date}, only people management will be available in {org}. Renewing the licence restores full access."),
        "restricted": ("Access to VAGLIO is restricted", "The licence for {org} expired more than 3 months ago. Only organisation management is available. Your data is kept; renewing the licence restores full access."),
    },
}


def license_reminder(*, to: str, kind: str, organisation: str, date: str, lang: str, copy_for_team: bool = False) -> Mail:
    lang = "en" if lang == "en" else "pl"
    title, lead = LICENSE_REMINDERS[lang][kind]
    lead = lead.format(org=organisation, date=date)
    contact = settings.mail_reply_to
    if lang == "pl":
        more = "W sprawie licencji odpowiedz na tę wiadomość" + (f" albo napisz na {contact}." if contact else ".")
        note = "Wiadomość do administratorów organizacji w VAGLIO."
        serial = "LICENCJA"
    else:
        more = "To discuss the licence, reply to this email" + (f" or write to {contact}." if contact else ".")
        note = "Sent to your organisation's VAGLIO administrators."
        serial = "LICENCE"
    body = _p(escape(lead)) + _button("VAGLIO", settings.app_url) + _p(escape(more), muted=True, size=13)
    html = _layout(lang=lang, preheader=lead, serial=serial, title=title, body=body, footer_note=note)
    subject = f"[{organisation}] {title}" if copy_for_team else title
    return Mail(to=to, subject=subject, html=html, text=_text(title, lead, [settings.app_url, more]), tag=f"license_{kind}")


def admin_added_notice(*, to: str, organisation: str, new_admin: str, actor: str, lang: str) -> Mail:
    """Powiadomienie administratorów organizacji o nowym administratorze dodanym przez zespół VAGLIO."""
    lang = "en" if lang == "en" else "pl"
    if lang == "pl":
        title = "Nowy administrator organizacji"
        lead = f"Zespół VAGLIO nadał rolę administratora w organizacji {organisation} adresowi {new_admin}."
        more = "Jeśli nie zlecaliście tej zmiany, odbierz uprawnienia w Administracji" + (f" i napisz do nas: {settings.mail_reply_to}" if settings.mail_reply_to else ".")
        rows = [("Organizacja", organisation), ("Nowy administrator", new_admin), ("Zmianę wykonał", actor)]
        note, serial = "Wiadomość do administratorów organizacji w VAGLIO.", "UPRAWNIENIA"
    else:
        title = "New organisation administrator"
        lead = f"The VAGLIO team granted the administrator role in {organisation} to {new_admin}."
        more = "If you did not request this, revoke the role in Administration" + (f" and contact us: {settings.mail_reply_to}" if settings.mail_reply_to else ".")
        rows = [("Organisation", organisation), ("New administrator", new_admin), ("Changed by", actor)]
        note, serial = "Sent to your organisation's VAGLIO administrators.", "PERMISSIONS"
    body = _p(escape(lead)) + _rows(rows) + _button("VAGLIO", settings.app_url) + _p(escape(more), muted=True, size=13)
    html = _layout(lang=lang, preheader=lead, serial=serial, title=title, body=body, footer_note=note)
    return Mail(to=to, subject=title, html=html, text=_text(title, lead, [new_admin, actor, more]), tag="admin_added")


def _text(title: str, lead: str, lines: list[str]) -> str:
    return "\n".join([title, "", lead, "", *[f"- {l}" for l in lines if l], "", " · ".join(x for x in ("VAGLIO", settings.mail_operator) if x), _site()])


# --- Wysyłka ----------------------------------------------------------------------------------

def send(mail: Mail) -> bool:
    """Wysyła przez Resend API. Zwraca False przy błędzie (błąd trafia do logu i do Sentry, jeśli włączone).

    Lokalnie (APP_ENV=local) bez RESEND_API_KEY treść wiadomości, razem z linkiem z zaproszenia, trafia do logu:
    tak pierwszy administrator ustawia hasło w emulatorze (./start.sh admin). W innych środowiskach nigdy.
    """
    if not settings.resend_api_key:
        if settings.app_env == "local":
            log.warning("mail lokalnie (bez RESEND_API_KEY, nie wysłano) → %s\n%s", mail.to, mail.text)
            return True
        log.info("mail (bez RESEND_API_KEY, nie wysłano): %s → %s", mail.tag, mail.subject)
        return False
    payload = {
        "from": settings.mail_from,
        "to": [mail.to],
        **({"reply_to": settings.mail_reply_to} if settings.mail_reply_to else {}),
        "subject": mail.subject,
        "html": mail.html,
        "text": mail.text,
        "tags": [{"name": "template", "value": mail.tag}],
    }
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {settings.resend_api_key}", "Content-Type": "application/json",
                 "User-Agent": "vaglio-api"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return 200 <= res.status < 300
    except (urllib.error.URLError, TimeoutError) as exc:
        status = getattr(exc, "code", None) or type(exc).__name__
        log.warning("mail %s: Resend odrzucił wysyłkę (%s)", mail.tag, status)
        # Do Sentry tylko szablon i kod błędu: bez wyjątku z ramkami, w których są adresat i treść
        try:
            import sentry_sdk
            sentry_sdk.capture_message(f"mail.send failed: {mail.tag} ({status})", level="warning")
        except ImportError:
            pass
        return False


def _preview(out_dir: str) -> None:
    from pathlib import Path

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    samples = {
        "invitation-pl": user_invitation(to="jan@example.com", inviter="Anna Nowak", organisation="Przykładowa organizacja", role="Walidator 2. linii", link=settings.app_url, lang="pl"),
        "invitation-en": user_invitation(to="jan@example.com", inviter="Anna Nowak", organisation="Example organisation", role="2nd line validator", link=settings.app_url, lang="en"),
        "password-reset-pl": password_reset(to="jan@example.com", link=settings.app_url, lang="pl"),
    }
    for name, m in samples.items():
        (out / f"{name}.html").write_text(m.html, encoding="utf-8")
    print(f"podgląd: {len(samples)} szablonów w {out}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) == 3 and sys.argv[1] == "preview":
        _preview(sys.argv[2])
    else:
        print("użycie: python -m app.mail preview <katalog>")
