import sys
import traceback


def main():
    try:
        print("[MailUnsub] Démarrage de l'application...")
        from app.gui.main_window import run_app
        return run_app()
    except Exception:
        print("[MailUnsub] ERREUR AU DÉMARRAGE :")
        traceback.print_exc()
        input("Appuie sur Entrée pour fermer...")
        return 1


if __name__ == "__main__":
    sys.exit(main())
