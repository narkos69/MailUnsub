import re
from urllib.parse import urlparse


SUSPICIOUS_TLDS = {
    "xyz", "top", "click", "zip", "cam", "icu", "rest",
    "monster", "buzz", "work", "quest", "gq", "tk", "ml",
    "cf", "ga", "loan", "win", "review", "country", "stream",
    "download", "racing", "science", "party", "date", "men",
}

KNOWN_SAFE_DOMAINS = {
    "spotify.com",
    "google.com",
    "gmail.com",
    "youtube.com",
    "microsoft.com",
    "live.com",
    "outlook.com",
    "github.com",
    "amazon.com",
    "amazon.fr",
    "paypal.com",
    "linkedin.com",
    "discord.com",
    "steamcommunity.com",
    "steampowered.com",
    "epicgames.com",
    "notion.so",
    "openai.com",
    "apple.com",
    "icloud.com",
    "netflix.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "twitch.tv",
    "shopify.com",
    "stripe.com",
    "doctolib.fr",
    "impots.gouv.fr",
    "gouv.fr",
    "laposte.fr",
    "chronopost.fr",
    "colissimo.fr",
}

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "yahoo.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
    "orange.fr",
    "free.fr",
    "sfr.fr",
    "laposte.net",
}

SUSPICIOUS_SUBJECT_KEYWORDS = {
    "urgent",
    "verify your account",
    "verify account",
    "claim",
    "winner",
    "gift",
    "free money",
    "limited time",
    "password expired",
    "security alert",
    "payment failed",
    "refund",
    "crypto",
    "airdrop",
    "congratulations",
    "you won",
    "action required",
    "suspended",
    "locked account",
    "invoice attached",
    "wire transfer",
    "bank account",
    "wallet",
    "metamask",
    "bonus",
    "prize",
    "delivery fee",
    "customs fee",
    "confirm identity",
    "login attempt",
    "unusual activity",
    "votre compte sera suspendu",
    "compte suspendu",
    "compte bloqué",
    "confirmer votre identité",
    "action requise",
    "mot de passe expiré",
    "paiement refusé",
    "remboursement",
    "colis bloqué",
    "frais de livraison",
    "frais de douane",
    "cadeau",
    "gagnez",
    "félicitations",
    "vous avez gagné",
    "activité inhabituelle",
    "connexion suspecte",
}


def root_domain(domain):
    if not domain:
        return ""

    domain = domain.lower().strip().strip(".").replace("www.", "")
    parts = [p for p in domain.split(".") if p]

    if len(parts) >= 2:
        # Cas simple volontairement, suffisant pour un outil local MVP.
        return ".".join(parts[-2:])

    return domain


def domain_from_email(email):
    if not email or "@" not in email:
        return ""

    return root_domain(email.split("@", 1)[1])


def domain_from_url(url):
    if not url:
        return ""

    try:
        parsed = urlparse(url)
        return root_domain(parsed.netloc)
    except Exception:
        return ""


def tld_from_domain(domain):
    if not domain or "." not in domain:
        return ""

    return domain.rsplit(".", 1)[-1].lower()


def same_root_domain(a, b):
    return bool(a and b and root_domain(a) == root_domain(b))


def parse_auth_results(headers):
    joined = " ".join([
        headers.get("Authentication-Results") or "",
        headers.get("authentication-results") or "",
        headers.get("Received-SPF") or "",
        headers.get("received-spf") or "",
    ]).lower()

    def status(name):
        if f"{name}=pass" in joined:
            return "pass"
        if f"{name}=fail" in joined:
            return "fail"
        if f"{name}=softfail" in joined:
            return "softfail"
        if f"{name}=neutral" in joined:
            return "neutral"
        if f"{name}=temperror" in joined or f"{name}=permerror" in joined:
            return "error"
        return "unknown"

    return {
        "spf": status("spf"),
        "dkim": status("dkim"),
        "dmarc": status("dmarc"),
    }


def has_suspicious_subject(subject):
    s = (subject or "").lower()
    found = []

    for kw in SUSPICIOUS_SUBJECT_KEYWORDS:
        if kw in s:
            found.append(kw)

    return found


def sender_local_part(email):
    if not email or "@" not in email:
        return ""

    return email.split("@", 1)[0].lower()


def local_part_suspicion(local):
    score = 0
    reasons = []

    if not local:
        return score, reasons

    digit_count = sum(1 for c in local if c.isdigit())
    hyphen_count = local.count("-") + local.count("_") + local.count(".")

    if digit_count >= 6:
        score += 15
        reasons.append("adresse avec beaucoup de chiffres")

    if hyphen_count >= 4:
        score += 10
        reasons.append("adresse avec beaucoup de séparateurs")

    if len(local) >= 30:
        score += 10
        reasons.append("adresse locale très longue")

    randomish = re.fullmatch(r"[a-z0-9._-]{18,}", local or "")
    if randomish and digit_count >= 4:
        score += 10
        reasons.append("adresse au format aléatoire")

    return score, reasons


def domain_shape_suspicion(domain):
    risk = 0
    reasons = []

    if not domain:
        return 25, ["domaine absent"]

    tld = tld_from_domain(domain)

    if tld in SUSPICIOUS_TLDS:
        risk += 25
        reasons.append(f"TLD souvent utilisé par le spam : .{tld}")

    if len(domain) > 35:
        risk += 15
        reasons.append("domaine très long")

    if domain.count("-") >= 2:
        risk += 15
        reasons.append("domaine avec beaucoup de tirets")

    if re.search(r"\d{4,}", domain):
        risk += 10
        reasons.append("domaine avec longue suite de chiffres")

    suspicious_words = ["login", "secure", "verify", "account", "gift", "prize", "claim", "bonus", "wallet", "crypto", "support"]
    matched = [w for w in suspicious_words if w in domain]

    if len(matched) >= 2:
        risk += 15
        reasons.append("domaine contenant plusieurs mots sensibles")

    return risk, reasons


def verdict_from_scores(trust, spam_risk):
    if trust >= 90 and spam_risk <= 15:
        return "fiable"

    if trust >= 70 and spam_risk <= 30:
        return "probablement fiable"

    if trust >= 50 and spam_risk <= 50:
        return "moyen / à vérifier"

    if spam_risk >= 75 or trust <= 25:
        return "spam ou arnaque probable"

    return "suspect"


def analyze_sender(sender_email, subject, headers, unsubscribe_url=None, method=None, seen_count=1):
    sender_domain = domain_from_email(sender_email)
    unsub_domain = domain_from_url(unsubscribe_url)

    trust = 50
    spam_risk = 20
    reasons = []

    auth = parse_auth_results(headers)

    if auth["spf"] == "pass":
        trust += 15
        spam_risk -= 8
        reasons.append("SPF validé")
    elif auth["spf"] in {"fail", "softfail", "error"}:
        trust -= 25
        spam_risk += 25
        reasons.append(f"SPF {auth['spf']}")
    else:
        trust -= 5
        spam_risk += 5
        reasons.append("SPF non trouvé")

    if auth["dkim"] == "pass":
        trust += 18
        spam_risk -= 10
        reasons.append("DKIM validé")
    elif auth["dkim"] in {"fail", "softfail", "error"}:
        trust -= 25
        spam_risk += 25
        reasons.append(f"DKIM {auth['dkim']}")
    else:
        trust -= 5
        spam_risk += 5
        reasons.append("DKIM non trouvé")

    if auth["dmarc"] == "pass":
        trust += 20
        spam_risk -= 12
        reasons.append("DMARC validé")
    elif auth["dmarc"] in {"fail", "softfail", "error"}:
        trust -= 30
        spam_risk += 30
        reasons.append(f"DMARC {auth['dmarc']}")
    else:
        trust -= 8
        spam_risk += 8
        reasons.append("DMARC non trouvé")

    if sender_domain in KNOWN_SAFE_DOMAINS:
        trust += 20
        spam_risk -= 20
        reasons.append("domaine connu fiable")

    if sender_domain in FREE_EMAIL_DOMAINS:
        # Pas forcément mauvais, mais étrange pour une newsletter commerciale.
        trust -= 5
        spam_risk += 8
        reasons.append("domaine email gratuit")

    domain_risk, domain_reasons = domain_shape_suspicion(sender_domain)
    spam_risk += domain_risk
    trust -= int(domain_risk * 0.5)
    reasons.extend(domain_reasons)

    local_risk, local_reasons = local_part_suspicion(sender_local_part(sender_email))
    spam_risk += local_risk
    trust -= int(local_risk * 0.5)
    reasons.extend(local_reasons)

    subject_hits = has_suspicious_subject(subject)
    if subject_hits:
        penalty = min(35, 12 * len(subject_hits))
        spam_risk += penalty
        trust -= int(penalty * 0.5)
        reasons.append("mots suspects sujet : " + ", ".join(subject_hits[:4]))

    list_unsub = headers.get("List-Unsubscribe") or headers.get("list-unsubscribe")
    list_unsub_post = headers.get("List-Unsubscribe-Post") or headers.get("list-unsubscribe-post")

    if list_unsub:
        trust += 5
        spam_risk -= 5
        reasons.append("header List-Unsubscribe présent")
    else:
        spam_risk += 10
        trust -= 5
        reasons.append("pas de header List-Unsubscribe")

    if list_unsub_post and "one-click" in list_unsub_post.lower():
        trust += 8
        spam_risk -= 5
        reasons.append("one-click unsubscribe officiel")

    if unsubscribe_url:
        if unsubscribe_url.lower().startswith("https://"):
            trust += 5
            spam_risk -= 3
            reasons.append("lien unsubscribe HTTPS")
        else:
            trust -= 15
            spam_risk += 20
            reasons.append("lien unsubscribe non HTTPS")

        if unsub_domain and sender_domain:
            if same_root_domain(sender_domain, unsub_domain):
                trust += 10
                spam_risk -= 8
                reasons.append("domaine unsubscribe cohérent")
            else:
                trust -= 15
                spam_risk += 18
                reasons.append(f"domaine unsubscribe différent : {unsub_domain}")

    if int(seen_count or 0) >= 3:
        trust += 5
        spam_risk -= 5
        reasons.append("expéditeur vu plusieurs fois")

    trust = max(0, min(100, int(trust)))
    spam_risk = max(0, min(100, int(spam_risk)))

    verdict = verdict_from_scores(trust, spam_risk)

    return {
        "trust_score": trust,
        "spam_risk": spam_risk,
        "verdict": verdict,
        "reasons": ", ".join(dict.fromkeys(reasons)),
        "sender_domain": sender_domain,
        "auth_spf": auth["spf"],
        "auth_dkim": auth["dkim"],
        "auth_dmarc": auth["dmarc"],
    }
