# ============================================================
# MAILUNSUB - GOOGLE OAUTH CONFIG
# ============================================================
#
# CE FICHIER DOIT ETRE PRESENT :
# app/core/oauth_client_config.py
#
# L'utilisateur final ne touche pas à ce fichier.
#
# Toi, développeur :
# 1. Google Cloud Console
# 2. APIs & Services > Credentials
# 3. Create credentials > OAuth client ID
# 4. Application type : Desktop app
# 5. Copie le Client ID ici
#
# ============================================================

GOOGLE_OAUTH_CLIENT_ID = "********************.apps.googleusercontent.com"
GOOGLE_OAUTH_CLIENT_SECRET = "*************"

GOOGLE_OAUTH_PROJECT_ID = "mailunsub-gui"

GOOGLE_OAUTH_CLIENT_CONFIG = {
    "installed": {
        "client_id": GOOGLE_OAUTH_CLIENT_ID,
        "project_id": GOOGLE_OAUTH_PROJECT_ID,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_secret": GOOGLE_OAUTH_CLIENT_SECRET,
        "redirect_uris": [
            "http://localhost"
        ]
    }
}


def is_oauth_configured():
    return (
        GOOGLE_OAUTH_CLIENT_ID
        and "REMPLACE_MOI" not in GOOGLE_OAUTH_CLIENT_ID
        and GOOGLE_OAUTH_CLIENT_ID.endswith(".apps.googleusercontent.com")
    )
