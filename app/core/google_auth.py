from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow

from app.core.oauth_client_config import GOOGLE_OAUTH_CLIENT_CONFIG, is_oauth_configured

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.settings.basic",
]

TOKEN_FILE = Path("token.json")


def save_credentials(creds: Credentials) -> None:
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")


def is_connected():
    if not TOKEN_FILE.exists():
        return False

    try:
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

        if creds and creds.valid:
            return True

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            save_credentials(creds)
            return True

    except Exception:
        return False

    return False


def login_with_google() -> Credentials:
    if not is_oauth_configured():
        raise RuntimeError(
            "OAuth Google non configuré. Ouvre app/core/oauth_client_config.py "
            "et remplace GOOGLE_OAUTH_CLIENT_ID par ton vrai Client ID Google."
        )

    flow = InstalledAppFlow.from_client_config(GOOGLE_OAUTH_CLIENT_CONFIG, SCOPES)
    creds = flow.run_local_server(
        port=0,
        success_message="Connexion réussie. Tu peux revenir dans MailUnsub.",
        open_browser=True,
    )
    save_credentials(creds)
    return creds


def load_credentials() -> Credentials:
    if not TOKEN_FILE.exists():
        raise RuntimeError("Compte Google non connecté.")

    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_credentials(creds)

    if not creds.valid:
        raise RuntimeError("Token Google invalide. Reconnecte-toi.")

    return creds


def logout():
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()
