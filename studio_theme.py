"""Dealer Atlas 3.0 — commercial automotive research design tokens.

A restrained dealer-enterprise system: ink, carbon, off-white, steel and a
single oxblood accent. Components are shared across every research workspace.
"""
INK = "#182B3A"
STEEL = "#506575"
OXBLOOD = "#AD3542"
PAPER = "#F2F4F5"
MUTED = "#788896"

APP_QSS = """
* {
  font-family: "Helvetica Neue", "Avenir Next", Arial;
  font-size: 12px;
  color: #253746;
}
QMainWindow, QWidget#base { background-color: #F3F5F6; }
QWidget#page { background: transparent; }
QFrame#sidebar { background-color: #172633; border-right: 1px solid #0F202D; }
QFrame#brand { background: #12212E; border-bottom: 1px solid #31404C; }
QLabel#brandTitle { color: #FFFFFF; font-size: 23px; font-weight: 800; letter-spacing: 1.3px; }
QLabel#brandSub { color: #A5B7C4; font-size: 10px; font-weight: 690; letter-spacing: 1.6px; }
QLabel#navLabel { color: #8498A9; font-size: 10px; font-weight: 750; letter-spacing: 1.3px; }
QLabel#navFooter { color: #8DA0AE; font-size: 10.5px; }
QPushButton#nav {
  background: transparent;
  border: 0;
  border-left: 3px solid transparent;
  border-radius: 0;
  color: #CED9E1;
  text-align: left;
  font-size: 12px;
  font-weight: 560;
  padding: 10px 18px 10px 16px;
}
QPushButton#nav:hover { background: #223747; color: white; }
QPushButton#nav:checked {
  background: #2A4354;
  color: white;
  border-left: 3px solid #C34A55;
  font-weight: 740;
}
QFrame#header { background: #FFFFFF; border-bottom: 1px solid #DCE3E8; }
QLabel#eyebrow { color: #9E3441; font-size: 10px; font-weight: 800; letter-spacing: 1.25px; }
QLabel#title { color: #142B3B; font-size: 24px; font-weight: 790; }
QLabel#subtitle { color: #778A99; font-size: 11px; }
QLabel#heading { color: #172C3C; font-size: 17px; font-weight: 760; }
QLabel#muted { color: #708394; font-size: 10.5px; }
QLabel#kpiValue { color: #172E40; font-size: 26px; font-weight: 800; }
QLabel#kpiLabel { color: #6D8192; font-size: 10px; font-weight: 740; letter-spacing: .35px; }
QFrame#kpis { background: #FFFFFF; border: 1px solid #DFE5EA; border-radius: 7px; }
QFrame#panel { background: #FFFFFF; border: 1px solid #DDE4E9; border-radius: 7px; }
QFrame#hero { background: #183145; border: 1px solid #183145; border-radius: 7px; }
QLabel#heroTitle { color: #FFFFFF; font-size: 25px; font-weight: 760; }
QLabel#heroSub { color: #C9D6DF; font-size: 11px; }
QLabel#heroEyebrow { color: #B9D0E0; font-size: 10px; font-weight: 760; letter-spacing: 1.1px; }
QLabel#chipLabel { color: #687C8D; font-size: 10px; font-weight: 700; }
QLabel#toolbarHint { color: #738596; font-size: 10px; }
QLabel#liveBadge {
  color: #247057; background: #E9F3EF;
  border: 1px solid #D8E9E1;
  border-radius: 5px; padding: 8px 11px;
  font-size: 10px; font-weight: 770;
}
QLineEdit, QComboBox, QSpinBox {
  background: #FFFFFF; border: 1px solid #CDD8E0;
  border-radius: 4px; padding: 8px 10px;
  color: #21394A; min-height: 18px;
  selection-background-color: #D6E6F0;
}
QLineEdit:hover, QComboBox:hover { border-color: #9EB1BF; }
QLineEdit:focus, QComboBox:focus { border: 1px solid #497B9D; background: #FFFFFF; }
QComboBox::drop-down { border: 0; width: 23px; }
QComboBox QAbstractItemView {
  background: #FFFFFF; border: 1px solid #C7D4DE;
  color: #253A4B; selection-background-color: #DCEAF4;
}
QPushButton#primary {
  background: #AF3442; color: #FFFFFF;
  border: 1px solid #AF3442; border-radius: 4px;
  padding: 9px 13px; font-size: 11px; font-weight: 750;
}
QPushButton#primary:hover { background: #8F2935; border-color: #8F2935; }
QPushButton#secondary {
  background: #FFFFFF; color: #284156;
  border: 1px solid #C9D5DF; border-radius: 4px;
  padding: 9px 12px; font-size: 11px; font-weight: 690;
}
QPushButton#secondary:hover { background: #ECF3F7; border-color: #9DB5C6; }
QPushButton#quiet {
  background: #F0F4F6; color: #3A5367;
  border: 1px solid #E0E8ED; border-radius: 4px;
  padding: 9px 12px; font-weight: 690; font-size: 10.5px;
}
QPushButton#quiet:hover { background: #E4EDF3; border-color: #BBCCD8; }
QPushButton#command {
  background: #F5F7F8; color: #62798D;
  border: 1px solid #DCE4EA; border-radius: 5px;
  text-align: left; padding: 10px 12px; font-weight: 610;
}
QPushButton#command:hover { background: #E9F1F6; border-color: #B6C9D6; }
QPushButton:disabled {
  background: #F3F5F6; border-color: #E5EAEE; color: #A9B5BF;
}
QTableView {
  background: #FFFFFF;
  alternate-background-color: #F9FBFC;
  border: 1px solid #DDE5EA;
  border-radius: 5px;
  gridline-color: #EBF0F3;
  selection-background-color: #DCEAF4;
  selection-color: #15344A;
  outline: none;
}
QTableView::item { padding-left: 7px; padding-right: 7px; }
QTableView::item:hover { background: #EEF4F8; }
QHeaderView::section {
  background: #EDF2F5; color: #516B7E;
  font-size: 10px; font-weight: 760;
  border: 0; border-bottom: 1px solid #CDD9E1;
  border-right: 1px solid #DFE7ED;
  padding: 9px 8px;
}
QTableCornerButton::section { background: #EDF2F5; border: none; }
QTextBrowser, QTextEdit, QPlainTextEdit {
  background: #FFFFFF; border: none;
  font-size: 12px; color: #283F50;
  selection-background-color: #DCE8F0;
}
QTextEdit#noteEditor {
  background: #FCFDFD;
  border: 1px solid #CDD9E2;
  border-radius: 4px;
  padding: 8px;
}
QSplitter::handle { background: #E4EBF0; width: 6px; }
QStatusBar {
  background: #FFFFFF; border-top: 1px solid #DFE6EB;
  color: #6E8392; font-size: 10.5px; min-height: 23px;
}
QScrollBar:vertical { width: 10px; background: #F3F6F8; border: 0; }
QScrollBar::handle:vertical {
  background: #C5D1DA; border-radius: 4px;
  min-height: 25px; margin: 2px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { height: 10px; background: #F3F6F8; border: 0; }
QScrollBar::handle:horizontal {
  background: #C5D1DA; border-radius: 4px;
  min-width: 25px; margin: 2px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QDialog { background: #F6F8F9; }
QListWidget {
  background: #FFFFFF; border: 1px solid #DCE5EA;
  border-radius: 5px; outline: none;
}
QListWidget::item { padding: 10px; border-bottom: 1px solid #EDF2F4; }
QListWidget::item:selected { color: #172F41; background: #DDEBF4; }
QMenu { background: #FFFFFF; border: 1px solid #CDD8E1; padding: 5px; }
QMenu::item { padding: 8px 22px 8px 13px; }
QMenu::item:selected { color: #182F41; background: #E6F0F6; }
QToolTip { background: #1D384D; color: #FFFFFF; border: 1px solid #1D384D; padding: 6px; }
"""

APP_QSS += """
QTabWidget::pane {
  background: #FFFFFF;
  border: 1px solid #DDE6EC;
  border-top: 2px solid #D9E3EA;
  border-radius: 5px;
}
QTabBar::tab {
  background: #ECF1F4;
  color: #587082;
  border: 1px solid #D8E1E7;
  border-bottom: 0;
  padding: 11px 20px;
  font-size: 11px;
  font-weight: 700;
  min-width: 110px;
}
QTabBar::tab:hover { background: #E3EBF0; color: #233E51; }
QTabBar::tab:selected {
  background: #FFFFFF;
  color: #19364A;
  border-top: 3px solid #B53844;
  padding-top: 9px;
}
QTableWidget {
  background: #FFFFFF;
  alternate-background-color: #FAFBFC;
  border: 1px solid #DCE5EB;
  gridline-color: #ECF1F4;
  selection-background-color: #D9E9F2;
  selection-color: #1C394E;
}
QTableWidget::item { padding: 5px 8px; }
QLabel#emptyHint {
  background: #F2F6F8;
  border: 1px solid #DDE8EF;
  border-left: 3px solid #557D98;
  border-radius: 4px;
  color: #5B7284;
  font-size: 11px;
  padding: 12px 15px;
}

"""
