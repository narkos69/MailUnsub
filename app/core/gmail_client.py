import base64
from email.mime.text import MIMEText

from googleapiclient.discovery import build

from app.core.google_auth import load_credentials


METADATA_HEADERS = [
    "From",
    "Subject",
    "Date",
    "List-Unsubscribe",
    "List-Unsubscribe-Post",
    "Authentication-Results",
    "DKIM-Signature",
    "Received-SPF",
]


def get_gmail_service():
    creds = load_credentials()
    return build("gmail", "v1", credentials=creds)


def get_profile(service):
    return service.users().getProfile(userId="me").execute()


def list_message_ids(service, query="", max_results=100):
    # Pagination Gmail : avant on ne récupérait qu'une seule page.
    # Maintenant on continue jusqu'à max_results.
    ids = []
    page_token = None

    while len(ids) < max_results:
        remaining = max_results - len(ids)
        page_size = min(500, remaining)

        request = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=page_size,
            pageToken=page_token,
        )

        response = request.execute()
        ids.extend([m["id"] for m in response.get("messages", [])])

        page_token = response.get("nextPageToken")
        if not page_token:
            break

    return ids[:max_results]


def get_message_metadata(service, message_id):
    return service.users().messages().get(
        userId="me",
        id=message_id,
        format="metadata",
        metadataHeaders=METADATA_HEADERS,
    ).execute()


def batch_get_message_metadata(service, message_ids, chunk_size=50, progress_callback=None):
    results = {}
    errors = {}

    total = len(message_ids)
    done = 0

    for start in range(0, total, chunk_size):
        chunk = message_ids[start:start + chunk_size]
        batch = service.new_batch_http_request()

        def make_callback(mid):
            def callback(request_id, response, exception):
                nonlocal done
                done += 1

                if exception is not None:
                    errors[mid] = str(exception)
                else:
                    results[mid] = response

                if progress_callback:
                    progress_callback(done, total, f"Chargement headers {done}/{total}")

            return callback

        for mid in chunk:
            req = service.users().messages().get(
                userId="me",
                id=mid,
                format="metadata",
                metadataHeaders=METADATA_HEADERS,
            )
            batch.add(req, callback=make_callback(mid))

        batch.execute()

    return results, errors


def get_or_create_label(service, label_name):
    labels = service.users().labels().list(userId="me").execute().get("labels", [])

    for label in labels:
        if label.get("name") == label_name:
            return label["id"]

    created = service.users().labels().create(
        userId="me",
        body={
            "name": label_name,
            "labelListVisibility": "labelShow",
            "messageListVisibility": "show",
        },
    ).execute()

    return created["id"]


def modify_message(service, message_id, add_labels=None, remove_labels=None):
    service.users().messages().modify(
        userId="me",
        id=message_id,
        body={
            "addLabelIds": add_labels or [],
            "removeLabelIds": remove_labels or [],
        },
    ).execute()


def add_label(service, message_id, label_name):
    label_id = get_or_create_label(service, label_name)
    modify_message(service, message_id, add_labels=[label_id])


def archive_message(service, message_id):
    modify_message(service, message_id, remove_labels=["INBOX"])


def list_sender_message_ids(service, sender_email, max_results=100):
    if not sender_email:
        return []

    return list_message_ids(
        service,
        query=f"from:{sender_email}",
        max_results=max_results,
    )


def archive_sender(service, sender_email, max_results=100):
    ids = list_sender_message_ids(service, sender_email, max_results=max_results)
    count = 0

    for message_id in ids:
        archive_message(service, message_id)
        count += 1

    return count


def spam_sender_existing(service, sender_email, max_results=100):
    ids = list_sender_message_ids(service, sender_email, max_results=max_results)
    count = 0

    for message_id in ids:
        modify_message(
            service,
            message_id,
            add_labels=["SPAM"],
            remove_labels=["INBOX"],
        )
        count += 1

    return count


def trash_sender_existing(service, sender_email, max_results=100):
    ids = list_sender_message_ids(service, sender_email, max_results=max_results)
    count = 0

    for message_id in ids:
        service.users().messages().trash(
            userId="me",
            id=message_id,
        ).execute()
        count += 1

    return count


def create_mailto_draft(service, mailto, subject="Unsubscribe"):
    to_addr = mailto.replace("mailto:", "").split("?", 1)[0]

    msg = MIMEText("Please unsubscribe me from this mailing list.")
    msg["to"] = to_addr
    msg["subject"] = subject

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

    draft = service.users().drafts().create(
        userId="me",
        body={"message": {"raw": raw}},
    ).execute()

    return draft.get("id", "")


def create_archive_filter_for_sender(service, sender_email):
    if not sender_email:
        raise ValueError("Expéditeur manquant.")

    label_id = get_or_create_label(service, "MailUnsub/Blocked")

    body = {
        "criteria": {
            "from": sender_email,
        },
        "action": {
            "addLabelIds": [label_id],
            "removeLabelIds": ["INBOX", "UNREAD"],
        },
    }

    created = service.users().settings().filters().create(
        userId="me",
        body=body,
    ).execute()

    return created.get("id", "")


def create_trash_filter_for_sender(service, sender_email):
    if not sender_email:
        raise ValueError("Expéditeur manquant.")

    body = {
        "criteria": {
            "from": sender_email,
        },
        "action": {
            "addLabelIds": ["TRASH"],
            "removeLabelIds": ["INBOX", "UNREAD"],
        },
    }

    created = service.users().settings().filters().create(
        userId="me",
        body=body,
    ).execute()

    return created.get("id", "")
