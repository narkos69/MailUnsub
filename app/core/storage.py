import json
from pathlib import Path
from datetime import datetime

DATA_DIR = Path("data")
RESULTS_FILE = DATA_DIR / "results.json"
ACTIONS_FILE = DATA_DIR / "actions.json"
SETTINGS_FILE = DATA_DIR / "settings.json"


def ensure_data_dir():
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default):
    ensure_data_dir()

    if not path.exists():
        return default

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data):
    ensure_data_dir()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_results():
    return load_json(RESULTS_FILE, [])


def save_results(results):
    save_json(RESULTS_FILE, results)


def load_actions():
    return load_json(ACTIONS_FILE, [])


def save_actions(actions):
    save_json(ACTIONS_FILE, actions)


def clear_results():
    save_results([])
    # On ne supprime PAS les logs ici : l'utilisateur veut un résumé depuis le début.
    # Les logs restent dans data/actions.json.


def clear_all_actions():
    save_actions([])


def remove_results_by_ids(result_ids):
    ids = set(result_ids or [])

    if not ids:
        return 0

    results = load_results()
    before = len(results)

    results = [r for r in results if r.get("id") not in ids]

    save_results(results)
    return before - len(results)


def _max_date(a, b):
    if not a:
        return b or ""
    if not b:
        return a or ""
    return max(a, b)


def _merge_sender_result(existing, new_item):
    existing_ids = set(existing.get("message_ids", []))
    new_ids = set(new_item.get("message_ids", []))

    existing["message_ids"] = sorted(existing_ids | new_ids)
    existing["count"] = len(existing["message_ids"])

    existing["last_received_at"] = _max_date(
        existing.get("last_received_at") or existing.get("received_at"),
        new_item.get("last_received_at") or new_item.get("received_at"),
    )

    if (new_item.get("received_at") or "") >= (existing.get("received_at") or ""):
        existing["received_at"] = new_item.get("received_at", existing.get("received_at", ""))
        existing["subject"] = new_item.get("subject", existing.get("subject", ""))
        existing["snippet"] = new_item.get("snippet", existing.get("snippet", ""))

    if int(new_item.get("unsubscribe_score", 0)) > int(existing.get("unsubscribe_score", 0)):
        for key in ["method", "url", "mailto", "unsubscribe_score", "reason"]:
            existing[key] = new_item.get(key)

    for key in [
        "trust_score", "spam_risk", "verdict", "analysis_reasons",
        "sender_domain", "auth_spf", "auth_dkim", "auth_dmarc"
    ]:
        existing[key] = new_item.get(key, existing.get(key))

    if new_item.get("created_at", "") > existing.get("created_at", ""):
        existing["created_at"] = new_item.get("created_at", "")

    return existing


def add_results(new_results):
    old = load_results()
    by_sender = {}

    for item in old:
        key = (item.get("sender_email") or item.get("sender_domain") or item.get("id") or "").lower()

        if not item.get("last_received_at"):
            item["last_received_at"] = item.get("received_at") or ""

        by_sender[key] = item

    added_or_updated = 0

    for item in new_results:
        key = (item.get("sender_email") or item.get("sender_domain") or item.get("id") or "").lower()

        if key in by_sender:
            before_count = len(by_sender[key].get("message_ids", []))
            by_sender[key] = _merge_sender_result(by_sender[key], item)
            after_count = len(by_sender[key].get("message_ids", []))

            if after_count > before_count:
                added_or_updated += 1
        else:
            by_sender[key] = item
            added_or_updated += 1

    merged = list(by_sender.values())

    merged.sort(
        key=lambda x: x.get("last_received_at") or x.get("received_at") or "",
        reverse=True,
    )

    save_results(merged)
    return added_or_updated


def add_action(action, success, detail, result_id=None):
    actions = load_actions()

    actions.append({
        "created_at": datetime.utcnow().isoformat(),
        "action": action,
        "success": bool(success),
        "detail": detail,
        "result_id": result_id,
    })

    save_actions(actions)


def action_stats():
    actions = load_actions()

    stats = {
        "total": len(actions),
        "success": 0,
        "failed": 0,
        "unsubscribe": 0,
        "stop_receiving": 0,
        "spam_sender": 0,
        "block_sender": 0,
        "mailto_draft": 0,
        "other": 0,
    }

    for entry in actions:
        action = entry.get("action") or "other"
        success = bool(entry.get("success"))

        if success:
            stats["success"] += 1
        else:
            stats["failed"] += 1

        if action in stats:
            if success:
                stats[action] += 1
        else:
            if success:
                stats["other"] += 1

    return stats


def load_settings():
    return load_json(SETTINGS_FILE, {})


def save_settings(settings):
    save_json(SETTINGS_FILE, settings)


def get_setting(key, default=None):
    settings = load_settings()
    return settings.get(key, default)


def set_setting(key, value):
    settings = load_settings()
    settings[key] = value
    save_settings(settings)
