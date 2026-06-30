from dataclasses import dataclass
import requests

HTTP_TIMEOUT_SECONDS = 15
AUTO_UNSUB_MIN_SCORE = 90


@dataclass
class ActionResult:
    success: bool
    detail: str


def execute_one_click_post(url, confidence):
    if not url:
        return ActionResult(False, "URL manquante.")

    if not url.lower().startswith("https://"):
        return ActionResult(False, "Refus : URL non HTTPS.")

    if int(confidence or 0) < AUTO_UNSUB_MIN_SCORE:
        return ActionResult(False, f"Refus : score {confidence}, minimum requis {AUTO_UNSUB_MIN_SCORE}.")

    try:
        response = requests.post(
            url,
            data={"List-Unsubscribe": "One-Click"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "MailUnsubGUI/2.0",
            },
            timeout=HTTP_TIMEOUT_SECONDS,
            allow_redirects=True,
        )

        if 200 <= response.status_code < 300:
            return ActionResult(True, f"Désabonnement validé. HTTP {response.status_code}")

        return ActionResult(False, f"Réponse non validée. HTTP {response.status_code}")

    except Exception as exc:
        return ActionResult(False, f"Erreur pendant le POST : {exc}")
