"""Friendly, offline-first Dealer Atlas onboarding and workspace selection."""
from __future__ import annotations
from PySide6.QtWidgets import (
    QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QFileDialog,QMessageBox
)

class WelcomeDialog(QDialog):
    """Returns choice: existing, demo, folder or cancelled."""
    def __init__(self,current_folder,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome to Dealer Atlas Professional")
        self.setMinimumSize(585,435)
        self.choice="existing"
        self.folder=str(current_folder)
        self.setModal(True)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(35,32,35,30)
        layout.setSpacing(16)
        brand=QLabel("DEALER ATLAS  /  PROFESSIONAL")
        brand.setObjectName("eyebrow")
        layout.addWidget(brand)
        title=QLabel("Your automotive intelligence workspace")
        title.setObjectName("heading")
        title.setWordWrap(True)
        layout.addWidget(title)
        lead=QLabel(
            "Explore public dealership information, monitor advertised inventory, "
            "review licensing evidence and create source-labeled reports. "
            "Your working database and research notes stay on this computer.")
        lead.setWordWrap(True);layout.addWidget(lead)
        self.where=QLabel("Current local data folder:\n"+str(current_folder))
        self.where.setObjectName("muted")
        self.where.setWordWrap(True)
        layout.addWidget(self.where)
        layout.addSpacing(12)
        row=QHBoxLayout()
        demo=self._action("EXPLORE DEMO","demo",primary=False)
        local=self._action("OPEN LOCAL WORKSPACE","existing",primary=True)
        row.addWidget(demo);row.addWidget(local)
        layout.addLayout(row)
        change=self._action("CHOOSE A DIFFERENT DATA FOLDER","folder",primary=False)
        layout.addWidget(change)
        caveat=QLabel(
            "Demonstration data is entirely fictional and stored separately. "
            "Official Florida license records must be imported from an "
            "attributed source; web discoveries are not proof of a valid license.")
        caveat.setObjectName("muted")
        caveat.setWordWrap(True)
        layout.addWidget(caveat)
        layout.addStretch(1)
    def _action(self,label,choice,primary=False):
        button=QPushButton(label)
        button.setObjectName("primary" if primary else "secondary")
        button.setMinimumHeight(43)
        button.clicked.connect(lambda:self.select(choice))
        return button
    def select(self,choice):
        if choice=="folder":
            chosen=QFileDialog.getExistingDirectory(
                self,"Select a private local research folder",self.folder)
            if not chosen:return
            self.folder=chosen
        self.choice=choice
        self.accept()
