"""Standalone settings window shared by Spotlight and the system tray."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCursor, QGuiApplication
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
    QLabel, QMessageBox, QPushButton, QSpinBox, QVBoxLayout,
)


class SpotlightSettings(QDialog):
    def __init__(self, prefs, shortcuts, read_startup, write_startup, create_shortcut):
        super().__init__()
        self.prefs = prefs
        self.read_startup = read_startup
        self.write_startup = write_startup
        self.create_shortcut = create_shortcut
        self.setWindowTitle("RemoBar · Settings")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(450)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)
        title = QLabel("Spotlight settings")
        title.setObjectName("title")
        layout.addWidget(title)

        def section(name):
            card = QFrame()
            card.setObjectName("card")
            form = QFormLayout(card)
            form.setContentsMargins(16, 14, 16, 16)
            form.setVerticalSpacing(10)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            heading = QLabel(name)
            heading.setObjectName("heading")
            form.addRow(heading)
            layout.addWidget(card)
            return form

        search = section("SEARCH & APPEARANCE")
        self.shortcut = QComboBox()
        for spec in shortcuts:
            self.shortcut.addItem(spec.title().replace("+", " + "), spec)
        search.addRow("Open Spotlight", self.shortcut)
        self.delay = QSpinBox()
        self.delay.setRange(30, 500)
        self.delay.setSuffix(" ms")
        self.delay.setSingleStep(5)
        search.addRow("Typing delay", self.delay)
        self.theme = QComboBox()
        self.theme.addItems(["Ocean", "Violet"])
        self.theme.currentTextChanged.connect(self.preview)
        search.addRow("Color theme", self.theme)

        windows = section("WINDOWS")
        self.startup = QCheckBox("Start RemoBar when I sign in")
        windows.addRow(self.startup)
        desktop = QPushButton("Create desktop shortcut")
        desktop.setAutoDefault(False)
        desktop.clicked.connect(self.make_shortcut)
        windows.addRow(desktop)
        standard = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(standard.Save | standard.Cancel)
        save = self.buttons.button(standard.Save)
        save.setObjectName("save")
        save.setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def preview(self, theme):
        accent = "#c4a4ff" if theme == "Violet" else "#65d3ff"
        self.setStyleSheet("""
            QDialog { background:#101827 }
            QWidget { font: 10pt "Segoe UI"; color:#e2eaf6 }
            #title { font-size:20px; font-weight:600 }
            #heading { color:ACCENT; font-size:12px; font-weight:600; letter-spacing:1px }
            #card { background:#192539; border:1px solid #314059; border-radius:14px }
            QComboBox,QSpinBox,QPushButton {
                background:#24344d; border:1px solid #415370; border-radius:7px;
                padding:6px 10px; min-height:20px
            }
            QComboBox,QSpinBox { min-width:185px }
            QAbstractItemView { background:#192539; selection-background-color:#405679 }
            QPushButton { min-width:68px }
            QPushButton:hover { background:#354968 }
            QComboBox:focus,QSpinBox:focus,QPushButton:focus { border-color:ACCENT }
            #save { background:ACCENT; color:#101827; font-weight:600 }
            #save:hover { background:#e0f2fe }
            QCheckBox:disabled { color:#a1aec2 }
        """.replace("ACCENT", accent))

    def present(self, window):
        if not self.isVisible():
            spec = self.prefs.value("shortcut", self.shortcut.itemData(0))
            self.shortcut.setCurrentIndex(max(0, self.shortcut.findData(spec)))
            self.delay.setValue(window._debounce.interval())
            self.theme.setCurrentIndex(max(0, self.theme.findText(self.prefs.value("theme", "Ocean"))))
            self.preview(self.theme.currentText())
            try:
                self.initial_startup = self.read_startup()
            except OSError:
                self.initial_startup = None
            self.startup.setEnabled(self.initial_startup is not None)
            self.startup.setChecked(bool(self.initial_startup))
            self.startup.setText("Start RemoBar when I sign in" if self.startup.isEnabled()
                                 else "Startup setting unavailable")
            self.adjustSize()
            screen = window.screen() if window.isVisible() else QGuiApplication.screenAt(QCursor.pos())
            if screen:
                self.move(screen.availableGeometry().center() - self.rect().center())
        self.showNormal()
        if window.isVisible():
            window.hide_spotlight()
        self.raise_()
        self.activateWindow()

    def make_shortcut(self):
        try:
            self.create_shortcut()
        except Exception as exc:
            QMessageBox.warning(self, "RemoBar", str(exc))
        else:
            QMessageBox.information(self, "RemoBar", "Desktop shortcut created.")

    def accept(self):
        if self.startup.isEnabled() and self.startup.isChecked() != self.initial_startup:
            try:
                self.write_startup(self.startup.isChecked())
            except OSError as exc:
                QMessageBox.warning(self, "RemoBar", str(exc))
                return
        self.prefs.setValue("theme", self.theme.currentText())
        self.prefs.setValue("delay", self.delay.value())
        self.prefs.setValue("shortcut", self.shortcut.currentData())
        self.prefs.sync()
        if self.prefs.status() != self.prefs.Status.NoError:
            QMessageBox.warning(self, "RemoBar", "Could not save settings.")
            return
        super().accept()
