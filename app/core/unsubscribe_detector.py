import re
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass
class UnsubscribeDetection:
    method: str
    url: str | None
    mailto: str | None
    confidence: int
    reason: str


def extract_https_url(value):
    if not value:
        return None

    matches = re.findall(r"https://[^>\s,]+", value, flags=re.IGNORECASE)
    return matches[0].strip("<>") if matches else None


def extract_any_url(value):
    if not value:
        return None

    matches = re.findall(r"https?://[^>\s,]+", value, flags=re.IGNORECASE)
    return matches[0].strip("<>") if matches else None


def extract_mailto(value):
    if not value:
        return None

    matches = re.findall(r"mailto:[^>\s,]+", value, flags=re.IGNORECASE)
    return matches[0].strip("<>") if matches else None


def domain_from_email(email):
    if not email or "@" not in email:
        return None
    return email.split("@", 1)[1].lower()


def domain_from_url(url):
    if not url:
        return None

    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return None


def same_root_domain(a, b):
    if not a or not b:
        return False

    ap = a.split(".")
    bp = b.split(".")

    return len(ap) >= 2 and len(bp) >= 2 and ".".join(ap[-2:]) == ".".join(bp[-2:])


def domain_bonus(sender_email, url):
    sender_domain = domain_from_email(sender_email)
    url_domain = domain_from_url(url)

    if not sender_domain or not url_domain:
        return 0

    if sender_domain == url_domain:
        return 15

    if same_root_domain(sender_domain, url_domain):
        return 10

    return -10


def detect_unsubscribe(headers, sender_email=None):
    list_unsub = headers.get("List-Unsubscribe") or headers.get("list-unsubscribe")
    list_unsub_post = headers.get("List-Unsubscribe-Post") or headers.get("list-unsubscribe-post")

    if list_unsub and list_unsub_post and "one-click" in list_unsub_post.lower():
        https_url = extract_https_url(list_unsub)

        if https_url:
            score = 80 + domain_bonus(sender_email, https_url)
            return UnsubscribeDetection(
                "one_click_post",
                https_url,
                None,
                max(0, min(100, score)),
                "One-click unsubscribe détecté via header officiel.",
            )

    if list_unsub:
        https_url = extract_https_url(list_unsub)

        if https_url:
            score = 65 + domain_bonus(sender_email, https_url)
            return UnsubscribeDetection(
                "header_url",
                https_url,
                None,
                max(0, min(100, score)),
                "Header List-Unsubscribe avec URL HTTPS.",
            )

        mailto = extract_mailto(list_unsub)

        if mailto:
            return UnsubscribeDetection(
                "mailto",
                None,
                mailto,
                70,
                "Header List-Unsubscribe avec mailto.",
            )

        any_url = extract_any_url(list_unsub)

        if any_url:
            return UnsubscribeDetection(
                "header_url_insecure",
                any_url,
                None,
                35,
                "URL non HTTPS dans List-Unsubscribe.",
            )

    return UnsubscribeDetection(
        "none",
        None,
        None,
        0,
        "Aucun one-click/header unsubscribe exploitable. Blocage/filtre disponible.",
    )
