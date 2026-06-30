from urllib.parse import urlparse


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

    ap = a.lower().split(".")
    bp = b.lower().split(".")

    return len(ap) >= 2 and len(bp) >= 2 and ".".join(ap[-2:]) == ".".join(bp[-2:])


def auth_passes(authentication_results):
    value = (authentication_results or "").lower()

    return {
        "spf": "spf=pass" in value,
        "dkim": "dkim=pass" in value,
        "dmarc": "dmarc=pass" in value,
    }


def compute_trust_score(sender_email, unsubscribe_url, headers):
    score = 0
    reasons = []

    auth_results = (
        headers.get("Authentication-Results")
        or headers.get("authentication-results")
        or headers.get("Received-SPF")
        or headers.get("received-spf")
        or ""
    )

    auth = auth_passes(auth_results)

    if auth["spf"]:
        score += 25
        reasons.append("SPF OK")
    else:
        reasons.append("SPF absent/non validé")

    if auth["dkim"]:
        score += 25
        reasons.append("DKIM OK")
    else:
        reasons.append("DKIM absent/non validé")

    if auth["dmarc"]:
        score += 25
        reasons.append("DMARC OK")
    else:
        reasons.append("DMARC absent/non validé")

    sender_domain = domain_from_email(sender_email)
    url_domain = domain_from_url(unsubscribe_url)

    if sender_domain and url_domain:
        if same_root_domain(sender_domain, url_domain):
            score += 15
            reasons.append("Domaine cohérent")
        else:
            score -= 15
            reasons.append("Domaine unsubscribe différent")

    list_unsub = headers.get("List-Unsubscribe") or headers.get("list-unsubscribe")
    list_unsub_post = headers.get("List-Unsubscribe-Post") or headers.get("list-unsubscribe-post")

    if list_unsub:
        score += 5
        reasons.append("Header unsubscribe officiel")

    if list_unsub_post and "one-click" in list_unsub_post.lower():
        score += 5
        reasons.append("One-click officiel")

    score = max(0, min(100, score))
    return score, ", ".join(reasons)
