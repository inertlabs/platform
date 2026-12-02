import re
import unicodedata
from typing import List

from django.conf import settings
from django.core import signing
from django.utils import timezone

BOOKING_HOSTS = (
    'calendly.com',
    'cal.com',
    'zohobookings.com',
    'savvycal.com',
    'tidycal.com',
    'meetings.hubspot.com',
    'wa.me',
    'api.whatsapp.com',
)

ROLE_LOCAL_PARTS = frozenset({
    'sales', 'marketing', 'partnerships', 'partner', 'business', 'press', 'outreach', 'growth',
})

_ZERO_WIDTH_CHARS = dict.fromkeys(map(ord, '\u200b\u200c\u200d\u2060\ufeff'))

_BOOKING_LINK = re.compile(
    r'(?<![\w.@-])(?:[\w-]+\.)*(?:' + '|'.join(re.escape(host) for host in BOOKING_HOSTS) + r')(?![\w-]|\.\w)'
)

_INSTITUTIONAL_DOMAIN = re.compile(r'(?:^|\.)(?:edu|ac|sch|k12|school|gov|mil)(?:\.[a-z]{2,3}){0,2}$')

_URL = re.compile(r'(?:https?://|\bwww\.)([\w.-]+)(/[^\s)\]>"\'?#]*)?')

_SIGNALS = {
    'call_to_action': [
        re.compile(r'\b(?:book|schedule|grab|pick|set up)\s+(?:a|some)\s+'
                   r'(?:quick\s+|short\s+|free\s+|\d+[- ]?min(?:ute)?\s+)?(?:time|call|chat|demo|slot|meeting)\s+'
                   r'(?:with (?:me|us|our team)\b|here\s*:|below\b)'),
        re.compile(r'\bhop on a (?:quick )?call with (?:me|us)\b'),
        re.compile(r'\b\d+[- ]?min(?:ute)?s?\s+(?:scoping|discovery|intro|strategy|consultation)\s+call\b'),
    ],
    'vendor_pitch': [
        re.compile(r"\b(?:i'm|i’m|im|i am)\s+(?:[\w'-]+(?:\s+[\w'-]+)?,\s+)?(?:the\s+)?(?:co-?)?founder of\b"
                   r"(?!\s+(?:(?:the|our|a|my)\s+)?(?:[\w'-]+\s+){0,3}(?:club|society|chapter|team)\b)"),
        re.compile(r'\bwe help (?:\w+ ){0,2}?(?:businesses|companies|brands|startups)\b'),
    ],
    'offer_guarantee': [
        re.compile(r'\bguarantee[sd]?\s+(?:\w+\s+){0,3}?'
                   r'(?:results|leads|mqls|traffic|meetings|sign-?ups|rankings?|roi)\b'),
        re.compile(r'\b(?:results|leads|roi)\s+guaranteed\b'),
        re.compile(r'\bmoney[- ]back\b'),
        re.compile(r'\brefund you\b'),
        re.compile(r'\b(?:just|only)\s+(?:in|for)\s+\$\s?\d'),
    ],
    'lead_gen_jargon': [
        re.compile(r'\bmqls?\b'),
        re.compile(r'\bicp\b'),
        re.compile(r'\b(?:qualified|b2b) leads\b'),
        re.compile(r'\blead generation\b'),
        re.compile(r'\b(?:1st|first) rank\b'),
        re.compile(r'\b(?:targeted outreach|outreach campaigns?)\b'),
        re.compile(r'\bseo (?:services|audit|agency|package|optimization)\b'),
        re.compile(r'\b(?:boost|improve) your (?:seo|search rankings?)\b'),
    ],
    'promotion': [
        re.compile(r'\btool submission\b'),
        re.compile(r"\b(?:sharing|introducing|we(?:'d| would) love to (?:share|introduce|feature))\s+"
                   r'(?!(?:my|a|an|the|this|our|your|some|it|feedback|screenshots?)\b)'
                   r'[^\s(.]+(?:\s+[^\s(.]+){0,3}\s*\(https?://(?!(?:www\.)?heliumedu\.com)'),
    ],
    'pricing': [
        re.compile(r'\$\s?\d[\d,]*(?:\.\d\d)?\s+(?:[\w-]+\s+){0,2}'
                   r'(?:pack|package|audit|retainer|bundle|consultation|setup fee)\b'),
    ],
}

_FLAG_THRESHOLD = 3

_FORM_TOKEN_SALT = 'helium.common.support-form'


def _normalize(text):
    return unicodedata.normalize('NFKC', text).translate(_ZERO_WIDTH_CHARS).casefold()


def _site(host):
    labels = host.strip('.').split('.')
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ('co', 'com', 'org', 'net'):
        return '.'.join(labels[-3:])
    return '.'.join(labels[-2:])


def _find_sender_signals(text, email):
    local, _, domain = email.rpartition('@')
    if not domain or _INSTITUTIONAL_DOMAIN.search(domain):
        return []

    signals = []
    if any(not path.strip('/') and _site(host) == _site(domain) for host, path in _URL.findall(text)):
        signals.append('self_promotion_link')
    if local in ROLE_LOCAL_PARTS:
        signals.append('role_address')

    return signals


def find_signals(subject: str, description: str, email: str) -> List[str]:
    text = _normalize(f'{subject}\n{description}')

    signals = [name for name, patterns in _SIGNALS.items() if any(p.search(text) for p in patterns)]
    if _BOOKING_LINK.search(text):
        signals.insert(0, 'booking_link')

    return signals + _find_sender_signals(text, _normalize(email))


def detect_solicitation(subject: str, description: str, email: str) -> List[str]:
    """
    Check a support submission for commercial solicitation (vendor pitches, booking links, lead-gen offers, product
    promotion). Signals match on commercial intent, not writing style, and at least three distinct signals are
    required. Sender signals (a commercial role address, a link to the sender's own homepage) never count for school
    and government addresses.

    :param subject: The submission's subject.
    :param description: The submission's description.
    :param email: The submitter's email address.
    :return: The matched signals if the submission is suspected spam, otherwise an empty list.
    """
    signals = find_signals(subject, description, email)

    return signals if len(signals) >= _FLAG_THRESHOLD else []


def issue_form_token() -> str:
    """
    Sign the moment the support form was loaded, for the submission to carry back.

    :return: The signed form token.
    """
    return signing.dumps(timezone.now().timestamp(), salt=_FORM_TOKEN_SALT)


def detect_automated_submission(form_token: str) -> List[str]:
    """
    Check a support submission's form token for signs that no person filled in the form: no token, a forged one, or
    one submitted sooner after the form loaded than a person could fill it in.

    :param form_token: The token from :func:`issue_form_token` that the submission carried.
    :return: The matched signal if the submission is suspected to be automated, otherwise an empty list.
    """
    if not form_token:
        return ['missing_form_token']

    try:
        loaded_at = signing.loads(form_token, salt=_FORM_TOKEN_SALT)
    except signing.BadSignature:
        return ['invalid_form_token']

    if timezone.now().timestamp() - loaded_at < settings.SUPPORT_FORM_MIN_FILL_SECONDS:
        return ['filled_too_fast']

    return []
