from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.core.gmail_client import (
    get_gmail_service,
    list_message_ids,
    batch_get_message_metadata,
)
from app.core.email_parser import header_list_to_dict, parse_sender, clean_snippet
from app.core.unsubscribe_detector import detect_unsubscribe
from app.core.sender_analyzer import analyze_sender
from app.core.storage import add_results, load_results


def parse_email_date_to_iso(headers, message):
    # Priorité à la vraie date de l'email.
    date_header = headers.get("Date") or headers.get("date")

    if date_header:
        try:
            dt = parsedate_to_datetime(date_header)
            if dt:
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc).isoformat()
        except Exception:
            pass

    # Fallback Gmail : date de réception interne.
    raw = message.get("internalDate")
    if raw:
        try:
            ts = int(raw) / 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        except Exception:
            pass

    # Ne surtout pas mettre datetime.now(), sinon l'app affiche aujourd'hui pour de vieux mails.
    return ""


def scan_gmail(limit, progress_callback=None):
    service = get_gmail_service()
    limit = max(1, min(limit, 5000))

    # Plus de limite à 365 jours : on scanne les mails les plus récents, tous âges confondus.
    # Gmail renvoie naturellement du plus récent au plus ancien.
    query = "-from:me"
    message_ids = list_message_ids(service, query=query, max_results=limit)

    existing = load_results()
    known_message_ids = set()

    for item in existing:
        for mid in item.get("message_ids", []):
            known_message_ids.add(mid)

    fresh_ids = [mid for mid in message_ids if mid not in known_message_ids]

    if not fresh_ids:
        if progress_callback:
            progress_callback(1, 1, "Aucun nouveau message à analyser")
        return 0

    if progress_callback:
        progress_callback(0, len(fresh_ids), f"{len(fresh_ids)} nouveau(x) message(s) à charger")

    messages, errors = batch_get_message_metadata(
        service,
        fresh_ids,
        chunk_size=25,
        progress_callback=progress_callback,
    )

    raw_items = []
    sender_counts = {}

    ordered_messages = [(mid, messages[mid]) for mid in fresh_ids if mid in messages]
    total_items = len(ordered_messages)

    for index, (message_id, message) in enumerate(ordered_messages, start=1):
        if progress_callback:
            progress_callback(index, total_items, f"Préparation analyse {index}/{total_items}")

        payload = message.get("payload", {})
        headers = header_list_to_dict(payload.get("headers", []))

        subject = headers.get("Subject") or headers.get("subject") or ""
        sender_raw = headers.get("From") or headers.get("from") or ""
        sender_name, sender_email = parse_sender(sender_raw)

        key = (sender_email or sender_raw or message_id).lower()
        sender_counts[key] = sender_counts.get(key, 0) + 1

        received_at = parse_email_date_to_iso(headers, message)

        raw_items.append({
            "message_id": message_id,
            "message": message,
            "headers": headers,
            "subject": subject,
            "sender_raw": sender_raw,
            "sender_name": sender_name,
            "sender_email": sender_email or "",
            "key": key,
            "received_at": received_at,
        })

    new_results = []
    total_raw = len(raw_items)

    for index, item in enumerate(raw_items, start=1):
        if progress_callback:
            progress_callback(index, total_raw, f"Analyse locale {index}/{total_raw}")

        message_id = item["message_id"]
        message = item["message"]
        headers = item["headers"]
        subject = item["subject"]
        sender_email = item["sender_email"]
        sender_name = item["sender_name"]
        sender_raw = item["sender_raw"]
        received_at = item["received_at"]

        detection = detect_unsubscribe(headers, sender_email=sender_email)

        analysis = analyze_sender(
            sender_email=sender_email,
            subject=subject,
            headers=headers,
            unsubscribe_url=detection.url,
            method=detection.method,
            seen_count=sender_counts.get(item["key"], 1),
        )

        result = {
            "id": (sender_email or message_id).lower(),
            "message_ids": [message_id],
            "gmail_message_id": message_id,
            "thread_id": message.get("threadId"),
            "count": 1,
            "sender": sender_name or sender_raw or "",
            "sender_email": sender_email or "",
            "sender_domain": analysis.get("sender_domain", ""),
            "subject": subject,
            "snippet": clean_snippet(message.get("snippet")),
            "method": detection.method,
            "url": detection.url,
            "mailto": detection.mailto,
            "unsubscribe_score": detection.confidence,
            "trust_score": analysis.get("trust_score", 0),
            "spam_risk": analysis.get("spam_risk", 0),
            "verdict": analysis.get("verdict", "moyen / à vérifier"),
            "analysis_reasons": analysis.get("reasons", ""),
            "auth_spf": analysis.get("auth_spf", "unknown"),
            "auth_dkim": analysis.get("auth_dkim", "unknown"),
            "auth_dmarc": analysis.get("auth_dmarc", "unknown"),
            "reason": detection.reason,
            "received_at": received_at,
            "last_received_at": received_at,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        new_results.append(result)

    if progress_callback:
        progress_callback(1, 1, "Sauvegarde des résultats")

    return add_results(new_results)
