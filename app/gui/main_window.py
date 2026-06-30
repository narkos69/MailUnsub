import sys
import webbrowser
import traceback
from datetime import datetime
from html import escape

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGroupBox,
    QDialogButtonBox,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QProgressBar,
    QTextEdit,
    QHeaderView,
    QAbstractItemView,
    QStyledItemDelegate,
    QStyle,
)

from app.core.google_auth import is_connected, logout
from app.core.gmail_client import (
    get_gmail_service,
    get_profile,
    archive_sender,
    create_mailto_draft,
    create_archive_filter_for_sender,
    create_trash_filter_for_sender,
    spam_sender_existing,
    trash_sender_existing,
)
from app.core.storage import (
    load_results,
    clear_results,
    add_action,
    remove_results_by_ids,
    load_actions,
    action_stats,
    get_setting,
    set_setting,
)
from app.core.unsubscribe_executor import execute_one_click_post
from app.gui.workers import LoginWorker, ScanWorker


CHECK_COLUMN = 0
ID_COLUMN = 11
EMAIL_COLUMN = 2
ACTION_COLUMN = 3


def format_date(value):
    if not value:
        return "Date inconnue"

    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return value[:16] if value else "Date inconnue"


def parse_date_sort_value(value):
    if not value:
        return 0

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def email_to_rich_html(email):
    email = email or ""

    if "@" not in email:
        return escape(email)

    local, domain = email.split("@", 1)
    return (
        f"<span>{escape(local)}</span>"
        f"<span style='font-weight:700;'>@{escape(domain)}</span>"
    )


class NoHoverDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        option.state &= ~QStyle.StateFlag.State_MouseOver
        super().paint(painter, option, index)


class SortableItem(QTableWidgetItem):
    def __lt__(self, other):
        left = self.data(Qt.ItemDataRole.UserRole)
        right = other.data(Qt.ItemDataRole.UserRole)

        if left is not None and right is not None:
            return left < right

        return super().__lt__(other)


class LogsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Logs / statistiques")
        self.resize(760, 560)

        layout = QVBoxLayout(self)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        layout.addWidget(self.text)

        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)

        self.refresh_content()

    def refresh_content(self):
        stats = action_stats()
        actions = load_actions()

        lines = []
        lines.append("STATISTIQUES DEPUIS LE DÉBUT")
        lines.append("=" * 40)
        lines.append(f"Actions totales : {stats.get('total', 0)}")
        lines.append(f"Succès : {stats.get('success', 0)}")
        lines.append(f"Échecs : {stats.get('failed', 0)}")
        lines.append("")
        lines.append(f"Désabonnements validés : {stats.get('unsubscribe', 0)}")
        lines.append(f"Expéditeurs filtrés avec 'Ne plus recevoir' : {stats.get('stop_receiving', 0)}")
        lines.append(f"Actions spam réussies : {stats.get('spam_sender', 0)}")
        lines.append(f"Expéditeurs bloqués : {stats.get('block_sender', 0)}")
        lines.append(f"Brouillons mailto créés : {stats.get('mailto_draft', 0)}")
        lines.append(f"Autres actions réussies : {stats.get('other', 0)}")
        lines.append("")
        lines.append("DERNIÈRES ACTIONS")
        lines.append("=" * 40)

        for entry in list(reversed(actions))[:80]:
            created_at = entry.get("created_at", "")
            action = entry.get("action", "")
            success = "OK" if entry.get("success") else "ÉCHEC"
            detail = entry.get("detail", "")
            lines.append(f"[{created_at}] {success} - {action} - {detail}")

        self.text.setPlainText("\\n".join(lines))


class OnboardingDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Bienvenue dans MailUnsub")
        self.resize(720, 520)

        layout = QVBoxLayout(self)

        title = QLabel("Bienvenue dans MailUnsub")
        title.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(title)

        content = QTextEdit()
        content.setReadOnly(True)
        content.setHtml("""
        <h3>Objectif de l'application</h3>
        <p>MailUnsub t'aide à analyser tes emails, repérer les expéditeurs récurrents, et choisir l'action adaptée.</p>

        <h3>Deux types d'actions</h3>
        <ul>
            <li><b>Désabonnement auto</b> : l'expéditeur propose une méthode automatique fiable. Utilise <b>Désabonnement sélection</b>.</li>
            <li><b>Filtrage / spam / blocage</b> : pas de désabonnement automatique fiable. Tu peux utiliser <b>Ne plus recevoir</b>, <b>Déplacer en spam</b> ou <b>Bloquer expéditeur</b>.</li>
        </ul>

        <h3>Sélection</h3>
        <p>Tu peux sélectionner avec <b>Ctrl + clic</b>, <b>Shift + clic</b>, ou utiliser les <b>checkbox</b>.</p>
        <p>L'application empêche de mélanger les deux types d'actions dans la même sélection pour éviter les erreurs.</p>

        <h3>Scores</h3>
        <ul>
            <li><b>Trust</b> : plus c'est haut, plus l'expéditeur semble fiable.</li>
            <li><b>Risque spam</b> : plus c'est haut, plus l'expéditeur est suspect.</li>
        </ul>

        <h3>Logs</h3>
        <p>Le bouton <b>Logs / statistiques</b> garde un résumé persistant des actions réussies et échouées.</p>
        """)
        layout.addWidget(content)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("J'ai compris")
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        print("[MailUnsub] MainWindow init start")

        self.setWindowTitle("MailUnsub")
        self.resize(1650, 850)
        self.thread_pool = QThreadPool()
        self._is_loading_table = False
        self._selection_guard = False
        self._selection_mode = None  # None, "auto_unsub", "manual_filter"

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        self._build_top_bar(layout)
        self._build_table(layout)
        self._build_actions(layout)
        self._build_details(layout)
        self._apply_styles()

        print("[MailUnsub] Widgets créés")

        self.update_connection_status()
        self.load_results()
        QTimer.singleShot(500, self.show_onboarding_if_needed)

        print("[MailUnsub] MainWindow init ok")

    def _build_top_bar(self, layout):
        top = QHBoxLayout()

        self.status_label = QLabel("Statut : non connecté")
        self.status_label.setStyleSheet("font-weight: bold;")

        self.scan_limit = QSpinBox()
        self.scan_limit.setMinimum(1)
        self.scan_limit.setMaximum(5000)
        self.scan_limit.setValue(1000)
        self.scan_limit.setToolTip("Nombre maximum d'emails à analyser pendant le scan.")

        self.login_button = QPushButton("Se connecter avec Google")
        self.login_button.setToolTip("Ouvre Google dans le navigateur pour autoriser l'accès Gmail. Aucun mot de passe n'est saisi dans l'application.")
        self.login_button.clicked.connect(self.login_google)

        self.logout_button = QPushButton("Déconnexion")
        self.logout_button.setToolTip("Supprime le token local de connexion Google.")
        self.logout_button.clicked.connect(self.logout_google)

        self.scan_button = QPushButton("Scanner Gmail")
        self.scan_button.setToolTip("Analyse les emails Gmail pour détecter les expéditeurs, le score de risque et les options de désabonnement.")
        self.scan_button.clicked.connect(self.scan_gmail)

        self.refresh_button = QPushButton("Rafraîchir")
        self.refresh_button.setToolTip("Recharge les résultats sauvegardés localement.")
        self.refresh_button.clicked.connect(self.load_results)

        top.addWidget(self.status_label)
        top.addStretch()
        top.addWidget(QLabel("Emails à scanner :"))
        top.addWidget(self.scan_limit)
        top.addWidget(self.login_button)
        top.addWidget(self.logout_button)
        top.addWidget(self.scan_button)
        top.addWidget(self.refresh_button)

        layout.addLayout(top)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

    def _build_table(self, layout):
        self.table = QTableWidget()
        self.table.setColumnCount(12)
        self.table.setHorizontalHeaderLabels([
            "✓",
            "Nom",
            "Email",
            "Action possible",
            "Date",
            "Trust",
            "Risque spam",
            "Verdict",
            "Désabonnement",
            "Nb",
            "Sujet",
            "ID",
        ])

        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        # Suppression réelle du hover gris.
        self.table.setItemDelegate(NoHoverDelegate(self.table))
        self.table.setMouseTracking(False)
        self.table.viewport().setMouseTracking(False)

        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        header = self.table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)

        self.table.setColumnWidth(CHECK_COLUMN, 42)
        self.table.setColumnWidth(1, 220)
        self.table.setColumnWidth(EMAIL_COLUMN, 430)
        self.table.setColumnWidth(3, 140)
        self.table.setColumnWidth(4, 80)
        self.table.setColumnWidth(5, 110)
        self.table.setColumnWidth(6, 170)
        self.table.setColumnWidth(7, 130)
        self.table.setColumnWidth(8, 150)
        self.table.setColumnWidth(9, 150)
        self.table.setColumnWidth(10, 70)
        self.table.setColumnWidth(11, 420)

        self.table.setColumnHidden(ID_COLUMN, True)

        header_tooltips = {
            0: "Coche cette ligne pour sélectionner l'expéditeur.",
            1: "Nom affiché de l'expéditeur. Clique pour trier.",
            2: "Adresse email complète. Le domaine @... est mis en gras.",
            3: "Date du dernier mail vu. Clique pour trier.",
            4: "Score de confiance local. Clique pour trier.",
            5: "Risque spam/arnaque local. Clique pour trier.",
            6: "Résumé du niveau de risque. Clique pour trier.",
            7: "Score de désabonnement automatique. Clique pour trier.",
            8: "Indique si l'expéditeur peut être désabonné automatiquement ou seulement filtré/bloqué/spam.",
            9: "Méthode trouvée. Clique pour trier.",
            10: "Nombre d'emails vus. Clique pour trier.",
            11: "Sujet du dernier email. Clique pour trier.",
        }

        for col, tip in header_tooltips.items():
            item = self.table.horizontalHeaderItem(col)
            if item:
                item.setToolTip(tip)

        self.table.itemSelectionChanged.connect(self.on_selection_changed)
        self.table.itemChanged.connect(self.on_item_changed)
        self.table.setSortingEnabled(True)

        layout.addWidget(self.table, stretch=1)

    def _make_group(self, title):
        group = QGroupBox(title)
        box = QHBoxLayout(group)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(6)
        return group, box

    def _build_actions(self, layout):
        row = QHBoxLayout()

        selection_group, selection_box = self._make_group("Sélection")
        self.check_all_button = QPushButton("Tout cocher")
        self.check_all_button.setToolTip("Coche tous les expéditeurs affichés.")
        self.check_all_button.clicked.connect(lambda: self.set_all_checked(True))

        self.uncheck_all_button = QPushButton("Tout décocher")
        self.uncheck_all_button.setToolTip("Décoche tous les expéditeurs affichés.")
        self.uncheck_all_button.clicked.connect(lambda: self.set_all_checked(False))

        selection_box.addWidget(self.check_all_button)
        selection_box.addWidget(self.uncheck_all_button)

        unsub_group, unsub_box = self._make_group("Désabonnement")
        self.unsub_button = QPushButton("Désabonnement sélection")
        self.unsub_button.setToolTip("Disponible uniquement pour les lignes marquées 'Désabonnement auto'. Les autres doivent être filtrées, mises en spam ou bloquées.")
        self.unsub_button.clicked.connect(self.action_unsubscribe_selected)

        self.mailto_button = QPushButton("Créer brouillon mailto")
        self.mailto_button.setToolTip("Crée un brouillon Gmail si une adresse mailto est disponible.")
        self.mailto_button.clicked.connect(self.action_mailto_selected)

        self.open_url_button = QPushButton("Ouvrir lien")
        self.open_url_button.setToolTip("Ouvre le lien de désabonnement dans le navigateur.")
        self.open_url_button.clicked.connect(self.action_open_url_selected)

        unsub_box.addWidget(self.unsub_button)
        unsub_box.addWidget(self.mailto_button)
        unsub_box.addWidget(self.open_url_button)

        filter_group, filter_box = self._make_group("Filtrage / blocage")
        self.stop_receive_button = QPushButton("Ne plus recevoir")
        self.stop_receive_button.setToolTip("Pour les expéditeurs sans désabonnement automatique : crée un filtre Gmail pour archiver les futurs emails.")
        self.stop_receive_button.clicked.connect(self.action_stop_receiving_selected)

        self.spam_button = QPushButton("Déplacer en spam")
        self.spam_button.setToolTip("Pour les expéditeurs sans désabonnement automatique fiable : déplace leurs emails existants vers Spam.")
        self.spam_button.clicked.connect(self.action_spam_selected)

        self.block_button = QPushButton("Bloquer expéditeur")
        self.block_button.setToolTip("Pour les expéditeurs sans désabonnement automatique fiable : tente de créer un filtre vers la corbeille.")
        self.block_button.clicked.connect(self.action_block_selected)

        filter_box.addWidget(self.stop_receive_button)
        filter_box.addWidget(self.spam_button)
        filter_box.addWidget(self.block_button)

        tools_group, tools_box = self._make_group("Outils")
        self.logs_button = QPushButton("Logs / statistiques")
        self.logs_button.setToolTip("Affiche le résumé persistant des actions effectuées depuis le début.")
        self.logs_button.clicked.connect(self.show_logs_dialog)

        self.help_button = QPushButton("Aide")
        self.help_button.setToolTip("Réaffiche l'onboarding et les explications d'utilisation.")
        self.help_button.clicked.connect(lambda: self.show_onboarding(force=True))

        self.clear_button = QPushButton("Effacer résultats locaux")
        self.clear_button.setToolTip("Supprime uniquement les résultats locaux, pas les emails Gmail ni les logs.")
        self.clear_button.clicked.connect(self.clear_local)

        tools_box.addWidget(self.logs_button)
        tools_box.addWidget(self.help_button)
        tools_box.addWidget(self.clear_button)

        row.addWidget(selection_group)
        row.addWidget(unsub_group)
        row.addWidget(filter_group)
        row.addWidget(tools_group)
        row.addStretch()

        layout.addLayout(row)

    def _build_details(self, layout):
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("Sélectionne ou coche une ligne pour voir les détails.")
        self.details.setToolTip("Détails complets de l'expéditeur sélectionné.")
        layout.addWidget(self.details)

    def _apply_styles(self):
        self.setStyleSheet("""
            QMainWindow { background: #f4f6fb; }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                margin-top: 8px;
                padding-top: 8px;
                background: #eef2ff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
            QPushButton {
                padding: 8px 12px;
                border-radius: 8px;
                background: #2563eb;
                color: white;
                font-weight: bold;
            }
            QPushButton:disabled { background: #94a3b8; }
            QTableWidget, QTextEdit {
                background: white;
                border: 1px solid #e5e7eb;
            }
            QTableWidget::item:selected {
                background: #bfdbfe;
                color: black;
            }
            QToolTip {
                background-color: #111827;
                color: white;
                border: 1px solid #374151;
                padding: 6px;
            }
        """)

    def update_connection_status(self):
        if is_connected():
            try:
                service = get_gmail_service()
                profile = get_profile(service)
                email = profile.get("emailAddress", "compte connecté")
                self.status_label.setText(f"Statut : connecté à {email}")
                self.login_button.setEnabled(False)
                self.logout_button.setEnabled(True)
                self.scan_button.setEnabled(True)
                return
            except Exception as exc:
                print("[MailUnsub] update_connection_status warning:", exc)

        self.status_label.setText("Statut : non connecté")
        self.login_button.setEnabled(True)
        self.logout_button.setEnabled(False)
        self.scan_button.setEnabled(False)

    def login_google(self):
        worker = LoginWorker()
        worker.signals.finished.connect(self.on_login_success)
        worker.signals.error.connect(self.on_worker_error)
        self.status_label.setText("Statut : ouverture de Google...")
        self.thread_pool.start(worker)

    def on_login_success(self, _):
        self.update_connection_status()
        QMessageBox.information(self, "Connexion Google", "Connexion réussie.")

    def logout_google(self):
        logout()
        self.update_connection_status()
        QMessageBox.information(self, "Déconnexion", "Compte Google déconnecté localement.")

    def scan_gmail(self):
        if not is_connected():
            QMessageBox.warning(self, "Connexion requise", "Connecte-toi d'abord avec Google.")
            return

        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.scan_button.setEnabled(False)

        worker = ScanWorker(self.scan_limit.value())
        worker.signals.progress.connect(self.on_scan_progress)
        worker.signals.finished.connect(self.on_scan_finished)
        worker.signals.error.connect(self.on_worker_error)
        self.thread_pool.start(worker)

    def on_scan_progress(self, index, total, message):
        if total:
            self.progress.setValue(int(index * 100 / total))
        self.status_label.setText(message)

    def on_scan_finished(self, created):
        self.scan_button.setEnabled(True)
        self.progress.setVisible(False)
        self.update_connection_status()
        self.load_results()
        self.status_label.setText(f"Scan terminé : {created} expéditeur(s) ajouté(s)/mis à jour.")

    def on_worker_error(self, error):
        self.scan_button.setEnabled(True)
        self.progress.setVisible(False)
        self.update_connection_status()
        QMessageBox.critical(self, "Erreur", error)


    def is_auto_unsub_result(self, result):
        return (result.get("method") == "one_click_post") and int(result.get("unsubscribe_score", 0) or 0) > 0

    def result_mode(self, result):
        return "auto_unsub" if self.is_auto_unsub_result(result) else "manual_filter"

    def result_action_label(self, result):
        if self.is_auto_unsub_result(result):
            return "Désabonnement auto"
        return "Filtrage / spam / blocage"

    def display_method_label(self, result):
        method = result.get("method", "")

        if method == "one_click_post":
            return "Désabonnement automatique"

        if method == "mailto":
            return "Brouillon email possible"

        if method == "header_url":
            return "Lien de désabonnement"

        if method == "header_url_insecure":
            return "Lien non sécurisé"

        if method == "none" or not method:
            return "Pas de désabonnement auto"

        return str(method)

    def mode_label(self, mode):
        if mode == "auto_unsub":
            return "désabonnement automatique"
        if mode == "manual_filter":
            return "filtrage / spam / blocage"
        return "aucun"

    def result_by_id(self, result_id):
        for r in load_results():
            if r.get("id") == result_id:
                return r
        return None

    def row_result(self, row):
        id_item = self.table.item(row, ID_COLUMN)
        if not id_item:
            return None
        return self.result_by_id(id_item.text())

    def update_action_buttons_for_mode(self, mode):
        # En mode désabonnement auto : bouton désabonnement actif.
        # En mode filtrage : désabonnement désactivé, filtres/spam/blocage actifs.
        if mode == "auto_unsub":
            self.unsub_button.setEnabled(True)
            self.stop_receive_button.setEnabled(False)
            self.spam_button.setEnabled(False)
            self.block_button.setEnabled(False)
            self.status_label.setText("Mode sélection : désabonnement automatique uniquement")
        elif mode == "manual_filter":
            self.unsub_button.setEnabled(False)
            self.stop_receive_button.setEnabled(True)
            self.spam_button.setEnabled(True)
            self.block_button.setEnabled(True)
            self.status_label.setText("Mode sélection : filtrage / spam / blocage uniquement")
        else:
            self.unsub_button.setEnabled(True)
            self.stop_receive_button.setEnabled(True)
            self.spam_button.setEnabled(True)
            self.block_button.setEnabled(True)

    def enforce_selection_mode(self, trigger_row=None):
        if self._selection_guard or self._is_loading_table:
            return

        self._selection_guard = True
        try:
            rows = sorted({idx.row() for idx in self.table.selectedIndexes()})

            checked_rows = []
            for row in range(self.table.rowCount()):
                item = self.table.item(row, CHECK_COLUMN)
                if item and item.checkState() == Qt.CheckState.Checked:
                    checked_rows.append(row)

            all_rows = []
            seen_rows = set()
            for row in rows + checked_rows:
                if row not in seen_rows:
                    all_rows.append(row)
                    seen_rows.add(row)

            if not all_rows:
                self._selection_mode = None
                self.update_action_buttons_for_mode(None)
                return

            # Le mode est déterminé par la ligne déclencheuse si possible,
            # sinon par la première ligne sélectionnée/cochée.
            base_row = trigger_row if trigger_row is not None else all_rows[0]
            base_result = self.row_result(base_row)
            if not base_result:
                self._selection_mode = None
                self.update_action_buttons_for_mode(None)
                return

            base_mode = self.result_mode(base_result)
            self._selection_mode = base_mode

            removed = 0
            for row in list(all_rows):
                result = self.row_result(row)
                if not result:
                    continue

                if self.result_mode(result) != base_mode:
                    # Décocher si coché
                    check_item = self.table.item(row, CHECK_COLUMN)
                    if check_item and check_item.checkState() == Qt.CheckState.Checked:
                        check_item.setCheckState(Qt.CheckState.Unchecked)

                    # Désélectionner la ligne incompatible
                    self.table.selectionModel().select(
                        self.table.model().index(row, 0),
                        self.table.selectionModel().SelectionFlag.Deselect | self.table.selectionModel().SelectionFlag.Rows
                    )
                    removed += 1

            self.update_action_buttons_for_mode(base_mode)

            if removed > 0:
                QMessageBox.information(
                    self,
                    "Sélection séparée",
                    "Tu ne peux pas mélanger les deux types d'actions dans une sélection multiple.\\n\\n"
                    f"Mode actuel : {self.mode_label(base_mode)}.\\n"
                    "Les lignes incompatibles ont été retirées de la sélection."
                )

        finally:
            self._selection_guard = False


    def make_item(self, text, sort_value=None, align_center=False, tooltip=None):
        item = SortableItem(str(text or ""))

        if sort_value is not None:
            item.setData(Qt.ItemDataRole.UserRole, sort_value)

        if align_center:
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        if tooltip is not None:
            item.setToolTip(str(tooltip))

        return item

    def make_email_widget(self, email):
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setText(email_to_rich_html(email))
        label.setToolTip(email or "")
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setMargin(4)
        label.setAutoFillBackground(False)
        label.setStyleSheet(
            "QLabel {"
            "background-color: transparent;"
            "color: black;"
            "padding-left: 2px;"
            "}"
        )
        return label

    def load_results(self):
        if not hasattr(self, "table"):
            return

        self._is_loading_table = True
        self.table.setSortingEnabled(False)
        results = load_results()
        self.table.setRowCount(0)

        for row, r in enumerate(results):
            self.table.insertRow(row)

            check_item = SortableItem("")
            check_item.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            check_item.setCheckState(Qt.CheckState.Unchecked)
            check_item.setToolTip("Coche cette case pour sélectionner cet expéditeur.")
            self.table.setItem(row, CHECK_COLUMN, check_item)

            raw_date = r.get("last_received_at") or r.get("received_at") or ""
            date_sort = parse_date_sort_value(raw_date)

            sender = r.get("sender", "")
            email = r.get("sender_email", "")
            subject = r.get("subject", "")

            row_items = [
                self.make_item(sender, str(sender).lower(), tooltip=sender),
                # Item invisible pour éviter la superposition avec le QLabel riche.
                # Il garde uniquement la valeur de tri et le tooltip.
                self.make_item("", str(email).lower(), tooltip=email),
                self.make_item(
                    self.result_action_label(r),
                    self.result_mode(r),
                    tooltip=(
                        "Désabonnement automatique disponible : tu peux utiliser le bouton Désabonnement sélection."
                        if self.is_auto_unsub_result(r)
                        else "Pas de désabonnement automatique fiable : utilise Ne plus recevoir, Spam ou Bloquer."
                    ),
                ),
                self.make_item(format_date(raw_date), date_sort, tooltip=raw_date or "Date inconnue"),
                self.make_item(str(r.get("trust_score", 0)), int(r.get("trust_score", 0)), True, "Score de confiance local"),
                self.make_item(str(r.get("spam_risk", 0)), int(r.get("spam_risk", 0)), True, "Risque spam local"),
                self.make_item(r.get("verdict", ""), str(r.get("verdict", "")).lower(), tooltip=r.get("analysis_reasons", "")),
                self.make_item(str(r.get("unsubscribe_score", 0)), int(r.get("unsubscribe_score", 0)), True, "Score de désabonnement automatique"),
                self.make_item(str(r.get("count", 1)), int(r.get("count", 1)), True, "Nombre d'emails vus pour cet expéditeur"),
                self.make_item(subject, str(subject).lower(), tooltip=subject),
                self.make_item(r.get("id", ""), str(r.get("id", "")).lower()),
            ]

            for offset, item in enumerate(row_items, start=1):
                self.table.setItem(row, offset, item)

            # QTableWidgetItem n'affiche pas le HTML.
            # On garde l'item texte brut pour le tri, et on ajoute un QLabel riche pour l'affichage.
            self.table.setCellWidget(row, EMAIL_COLUMN, self.make_email_widget(email))

            spam_risk = int(r.get("spam_risk", 0))
            trust = int(r.get("trust_score", 0))

            if spam_risk >= 75 or trust <= 25:
                color = QColor("#fecaca")
            elif spam_risk >= 50 or trust <= 45:
                color = QColor("#fed7aa")
            elif trust >= 75 and spam_risk <= 30:
                color = QColor("#dcfce7")
            else:
                color = QColor("#fef9c3")

            for col in range(self.table.columnCount()):
                item = self.table.item(row, col)
                if item:
                    item.setBackground(color)

        self.table.setSortingEnabled(True)
        self.table.sortItems(4, Qt.SortOrder.DescendingOrder)

        self.table.resizeColumnToContents(EMAIL_COLUMN)
        if self.table.columnWidth(EMAIL_COLUMN) < 430:
            self.table.setColumnWidth(EMAIL_COLUMN, 430)

        self.table.resizeColumnToContents(ACTION_COLUMN)
        if self.table.columnWidth(ACTION_COLUMN) < 190:
            self.table.setColumnWidth(ACTION_COLUMN, 190)

        self._is_loading_table = False

    def set_all_checked(self, checked):
        self._selection_guard = True
        try:
            if not checked:
                for row in range(self.table.rowCount()):
                    item = self.table.item(row, CHECK_COLUMN)
                    if item:
                        item.setCheckState(Qt.CheckState.Unchecked)
                self._selection_mode = None
                self.update_action_buttons_for_mode(None)
                return

            # Pour éviter de mélanger les modes, "Tout cocher" coche uniquement le mode courant.
            # Si aucun mode n'est actif, on privilégie les expéditeurs avec désabonnement automatique.
            mode = self._selection_mode
            if mode is None:
                mode = "auto_unsub"
                has_auto = any(
                    self.row_result(row) and self.result_mode(self.row_result(row)) == "auto_unsub"
                    for row in range(self.table.rowCount())
                )
                if not has_auto:
                    mode = "manual_filter"

            for row in range(self.table.rowCount()):
                item = self.table.item(row, CHECK_COLUMN)
                result = self.row_result(row)
                if item and result:
                    item.setCheckState(
                        Qt.CheckState.Checked
                        if self.result_mode(result) == mode
                        else Qt.CheckState.Unchecked
                    )

            self._selection_mode = mode
            self.update_action_buttons_for_mode(mode)

        finally:
            self._selection_guard = False

    def checked_results(self):
        ids = []

        for row in range(self.table.rowCount()):
            check_item = self.table.item(row, CHECK_COLUMN)
            id_item = self.table.item(row, ID_COLUMN)

            if check_item and id_item and check_item.checkState() == Qt.CheckState.Checked:
                ids.append(id_item.text())

        all_results = load_results()
        return [r for r in all_results if r.get("id") in ids]

    def selected_results(self):
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        ids = []

        for row in rows:
            id_item = self.table.item(row, ID_COLUMN)
            if id_item:
                ids.append(id_item.text())

        checked = self.checked_results()
        all_results = load_results()
        selected = [r for r in all_results if r.get("id") in ids]

        merged = []
        seen = set()

        for r in selected + checked:
            rid = r.get("id")
            if rid and rid not in seen:
                merged.append(r)
                seen.add(rid)

        return merged

    def selected_result(self):
        results = self.selected_results()
        return results[0] if results else None


    def on_item_changed(self, item):
        if self._selection_guard or self._is_loading_table:
            return

        if item.column() != CHECK_COLUMN:
            return

        if item.checkState() == Qt.CheckState.Checked:
            self.enforce_selection_mode(trigger_row=item.row())
        else:
            self.enforce_selection_mode()


    def on_selection_changed(self):
        if getattr(self, "_is_loading_table", False):
            return

        self.enforce_selection_mode()
        selected = self.selected_results()

        if not selected:
            self.details.clear()
            return

        if len(selected) > 1:
            mode = self.result_mode(selected[0]) if selected else None
            self.details.setText(
                f"{len(selected)} expéditeur(s) sélectionné(s) ou coché(s).\n"
                f"Mode : {self.mode_label(mode)}.\n\n"
                "Les sélections mixtes sont bloquées pour éviter d'appliquer la mauvaise action."
            )
            return

        r = selected[0]
        raw_date = r.get("last_received_at") or r.get("received_at") or ""

        self.details.setText(
            f"Nom : {r.get('sender')}\\n"
            f"Email : {r.get('sender_email')}\\n"
            f"Date dernier mail : {format_date(raw_date)}\\n"
            f"Domaine : {r.get('sender_domain')}\\n"
            f"Nombre d'emails vus : {r.get('count')}\\n"
            f"Sujet exemple : {r.get('subject')}\\n"
            f"Trust score : {r.get('trust_score')}\\n"
            f"Risque spam : {r.get('spam_risk')}\\n"
            f"Verdict : {r.get('verdict')}\\n"
            f"Analyse : {r.get('analysis_reasons')}\\n"
            f"SPF : {r.get('auth_spf')} | DKIM : {r.get('auth_dkim')} | DMARC : {r.get('auth_dmarc')}\\n"
            f"Score désabonnement : {r.get('unsubscribe_score')}\\n"
            f"Méthode : {self.display_method_label(r)}\\n"
            f"URL : {r.get('url') or '-'}\\n"
            f"Mailto : {r.get('mailto') or '-'}\\n"
            f"Raison désabonnement : {r.get('reason')}\\n\\n"
            f"Snippet :\\n{r.get('snippet') or ''}"
        )

    def _require_selection(self):
        results = self.selected_results()

        if not results:
            QMessageBox.warning(self, "Aucune sélection", "Sélectionne ou coche au moins une ligne dans le tableau.")
            return []

        return results

    def action_unsubscribe_selected(self):
        results = self._require_selection()
        if not results:
            return

        ok = 0
        fail = 0
        details = []
        remove_ids = []

        for r in results:
            if r.get("method") != "one_click_post":
                fail += 1
                details.append(f"{r.get('sender_email')} : désabonnement automatique indisponible")
                continue

            res = execute_one_click_post(r.get("url"), int(r.get("unsubscribe_score", 0)))
            add_action("unsubscribe", res.success, res.detail, r.get("id"))

            if res.success:
                ok += 1
                remove_ids.append(r.get("id"))
                details.append(f"{r.get('sender_email')} : désabonnement validé")
            else:
                fail += 1
                details.append(f"{r.get('sender_email')} : {res.detail}")

        if remove_ids:
            remove_results_by_ids(remove_ids)
            self.load_results()
            self.details.clear()

        if ok > 0:
            QMessageBox.information(
                self,
                "Désabonnement validé",
                f"{ok} désabonnement(s) validé(s) et retiré(s) du tableau.\\n"
                f"{fail} échec(s).\\n\\n" + "\\n".join(details[:20])
            )
        else:
            QMessageBox.warning(self, "Aucun désabonnement validé", "\\n".join(details[:20]))

    def action_stop_receiving_selected(self):
        results = self._require_selection()
        if not results:
            return

        service = get_gmail_service()
        seen = set()
        ok = 0
        fail = 0
        details = []

        for r in results:
            sender = r.get("sender_email")

            if not sender or sender in seen:
                continue

            seen.add(sender)

            try:
                filter_id = create_archive_filter_for_sender(service, sender)
                archived = archive_sender(service, sender, max_results=200)

                detail = f"Filtre archive créé {filter_id}, {archived} email(s) archivé(s)."
                add_action("stop_receiving", True, detail, r.get("id"))

                ok += 1
                details.append(f"{sender} : OK")

            except Exception as exc:
                add_action("stop_receiving", False, str(exc), r.get("id"))
                fail += 1
                details.append(f"{sender} : {exc}")

        if ok > 0:
            QMessageBox.information(
                self,
                "Ne plus recevoir",
                f"{ok} expéditeur(s) filtré(s).\\n{fail} échec(s).\\n\\n" + "\\n".join(details[:20])
            )
        else:
            QMessageBox.warning(self, "Aucun filtre créé", "\\n".join(details[:20]))

    def action_spam_selected(self):
        results = self._require_selection()
        if not results:
            return

        service = get_gmail_service()
        seen = set()
        ok = 0
        fail = 0
        details = []

        for r in results:
            sender = r.get("sender_email")

            if not sender or sender in seen:
                continue

            seen.add(sender)

            try:
                count = spam_sender_existing(service, sender, max_results=200)
                detail = f"{count} email(s) déplacé(s) en spam."
                add_action("spam_sender", True, detail, r.get("id"))

                ok += 1
                details.append(f"{sender} : {count} email(s)")

            except Exception as exc:
                add_action("spam_sender", False, str(exc), r.get("id"))
                fail += 1
                details.append(f"{sender} : {exc}")

        if ok > 0:
            QMessageBox.information(
                self,
                "Spam",
                f"{ok} expéditeur(s) traité(s).\\n{fail} échec(s).\\n\\n" + "\\n".join(details[:20])
            )
        else:
            QMessageBox.warning(self, "Aucun email déplacé", "\\n".join(details[:20]))

    def action_block_selected(self):
        results = self._require_selection()
        if not results:
            return

        service = get_gmail_service()
        seen = set()
        ok = 0
        fail = 0
        details = []

        for r in results:
            sender = r.get("sender_email")

            if not sender or sender in seen:
                continue

            seen.add(sender)

            try:
                filter_id = create_trash_filter_for_sender(service, sender)
                trashed = trash_sender_existing(service, sender, max_results=200)

                detail = f"Filtre corbeille créé {filter_id}, {trashed} email(s) déplacé(s)."
                add_action("block_sender", True, detail, r.get("id"))

                ok += 1
                details.append(f"{sender} : bloqué")

            except Exception as exc:
                add_action("block_sender", False, str(exc), r.get("id"))
                fail += 1
                details.append(f"{sender} : {exc}")

        if ok > 0:
            QMessageBox.information(
                self,
                "Blocage",
                f"{ok} expéditeur(s) bloqué(s).\\n{fail} échec(s).\\n\\n" + "\\n".join(details[:20])
            )
        else:
            QMessageBox.warning(self, "Aucun blocage effectué", "\\n".join(details[:20]))

    def action_mailto_selected(self):
        r = self.selected_result()

        if not r or not r.get("mailto"):
            QMessageBox.warning(self, "Mailto indisponible", "Sélectionne une ligne avec mailto.")
            return

        try:
            service = get_gmail_service()
            draft_id = create_mailto_draft(service, r.get("mailto"))

            detail = f"Brouillon Gmail créé : {draft_id}"
            add_action("mailto_draft", True, detail, r.get("id"))

            QMessageBox.information(self, "Brouillon créé", detail)

        except Exception as exc:
            add_action("mailto_draft", False, str(exc), r.get("id"))
            QMessageBox.critical(self, "Erreur", str(exc))

    def action_open_url_selected(self):
        r = self.selected_result()

        if not r or not r.get("url"):
            QMessageBox.warning(self, "URL indisponible", "Sélectionne une ligne avec URL.")
            return

        webbrowser.open(r.get("url"))

    def show_onboarding_if_needed(self):
        if not get_setting("onboarding_done", False):
            self.show_onboarding(force=False)

    def show_onboarding(self, force=False):
        if not force and get_setting("onboarding_done", False):
            return

        dialog = OnboardingDialog(self)
        if dialog.exec():
            set_setting("onboarding_done", True)

    def show_logs_dialog(self):
        dialog = LogsDialog(self)
        dialog.exec()

    def clear_local(self):
        clear_results()
        self.load_results()
        self.details.clear()


_APP_WINDOW = None


def run_app():
    global _APP_WINDOW

    print("[MailUnsub] Initialisation Qt...")
    app = QApplication.instance()

    if app is None:
        app = QApplication(sys.argv)

    try:
        print("[MailUnsub] Création de la fenêtre...")
        _APP_WINDOW = MainWindow()
        print("[MailUnsub] MainWindow créée.")
        _APP_WINDOW.show()
        _APP_WINDOW.raise_()
        _APP_WINDOW.activateWindow()
        print("[MailUnsub] Fenêtre affichée.")
    except BaseException:
        print("[MailUnsub] ERREUR DANS MainWindow :")
        traceback.print_exc()
        input("Appuie sur Entrée pour fermer...")
        return 1

    return app.exec()
