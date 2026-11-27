#!/usr/bin/env python3
"""Dealer Atlas — native Qt automotive intelligence dashboard."""
from __future__ import annotations
import csv, html, json, re, subprocess, sys, webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel, QTimer, QSettings
from PySide6.QtGui import QColor, QBrush, QShortcut, QKeySequence, QAction
from PySide6.QtWidgets import (
 QApplication,QMainWindow,QWidget,QFrame,QLabel,QPushButton,QLineEdit,QComboBox,
 QHBoxLayout,QVBoxLayout,QGridLayout,QTableView,QTextBrowser,QSplitter,
 QStackedWidget,QAbstractItemView,QMessageBox,QFileDialog,QCompleter,QInputDialog,
 QMenu,QSizePolicy
)
from database import Repository
from intelligence_store import IntelligenceStore
from inventory_store import InventoryStore
from market_pricing import MarketEngine
from new_inventory import NewInventoryStore
from email_inference import EmailInference
from dealer_sales import summaries, published_price_moves
from authorized_sales import AuthorizedSales
from contact_discovery import ContactStore
from inventory_intelligence import InventoryIntelligence
from vin_enrichment import VINDecoder
from florida_statewide import FloridaRegistry, FLORIDA_COUNTIES
from florida_discovery import CountyProgress
from workspace_store import WorkspaceStore
from studio_productivity import VehicleComparisonDialog, ResearchNoteDialog, LicenseRegistryDialog, report_dossier
from studio_theme import APP_QSS
from studio_search import CommandSearch
from studio_research import ResearchCenter
from studio_onboarding import WelcomeDialog
from portable_scheduler import install as install_daily_schedule,disable as disable_daily_schedule,installed as daily_schedule_installed
from authorized_inventory_import import import_authorized_inventory
import os
_configured=QSettings("Kurtz Global Entertainment","Dealer Atlas").value(
    "data/directory",str(Path.home()/"Documents"/"CentralFLDealerResearch"))
ROOT=Path(os.environ.get("DEALER_ATLAS_DATA_DIR",str(_configured)))
if "--data-dir" in sys.argv:
    position=sys.argv.index("--data-dir")
    if position+1>=len(sys.argv):
        raise SystemExit("--data-dir requires a local folder")
    ROOT=Path(sys.argv[position+1]).expanduser().resolve()
    del sys.argv[position:position+2]
if "--demo" in sys.argv:
    sys.argv.remove("--demo")
    from demo_seed import demo_folder,seed
    ROOT=demo_folder()
    os.environ["DEALER_ATLAS_DEMO"]="1"
    seed(ROOT)
os.environ["DEALER_ATLAS_DATA_DIR"]=str(ROOT)

HERE=Path(__file__).resolve().parent
QSS="""
*{font-family:"Helvetica Neue",Arial;font-size:12px;color:#22364A;}
QMainWindow,QWidget#base,QWidget#page{background:#F4F6F8;}
QFrame#sidebar{background:#14263A;}
QFrame#brand{background:#0E2033;border-bottom:1px solid #3A4B5B;}
QLabel#brandTitle{color:white;font-size:23px;font-weight:800;letter-spacing:1px;}
QLabel#brandSub{color:#BCC8D3;font-size:10px;font-weight:700;letter-spacing:1.4px;}
QLabel#navLabel{color:#98A9B9;font-size:10px;font-weight:700;letter-spacing:1.5px;}
QLabel#navFooter{color:#A7B6C3;font-size:11px;}
QPushButton#nav{background:transparent;color:#DFE6EC;text-align:left;
 border:none;border-left:3px solid transparent;padding:14px 17px;font-size:13px;}
QPushButton#nav:hover{background:#233C53;}
QPushButton#nav:checked{background:#294358;border-left:3px solid #C83E48;
 color:white;font-weight:700;}
QFrame#header{background:#FFF;border-bottom:1px solid #DBE3E9;}
QLabel#eyebrow{color:#A32D36;font-size:10px;font-weight:700;letter-spacing:1.6px;}
QLabel#title{color:#172E44;font-size:29px;font-weight:750;}
QLabel#subtitle{color:#6C7D8E;font-size:12px;}
QLabel#heading{color:#20374C;font-size:18px;font-weight:750;}
QLabel#muted{color:#738293;font-size:11px;}
QLabel#kpiValue{color:#1A3047;font-size:24px;font-weight:750;}
QLabel#kpiLabel{color:#738193;font-size:10px;font-weight:700;letter-spacing:.6px;}
QFrame#kpis,QFrame#panel{background:white;border:1px solid #DDE5EC;border-radius:8px;}
QFrame#hero{background:#142B42;border:0;border-radius:8px;}
QLabel#heroTitle{color:white;font-size:26px;font-weight:750;}
QLabel#heroSub{color:#CCD7E1;font-size:12px;}
QLabel#heroEyebrow{color:#C5D0DA;font-size:10px;font-weight:700;letter-spacing:1px;}
QLineEdit,QComboBox{background:white;border:1px solid #CCD7E0;border-radius:5px;
 padding:8px 10px;color:#23384D;selection-background-color:#D9E6EF;}
QLineEdit:focus,QComboBox:focus{border:1px solid #436A89;}
QComboBox QAbstractItemView{background:white;selection-background-color:#DDE9F1;}
QPushButton#primary{background:#B32B34;color:#FFF;border:1px solid #B32B34;
 border-radius:5px;padding:10px 15px;font-weight:700;}
QPushButton#primary:hover{background:#8F2029;}
QPushButton#secondary{background:#FFF;border:1px solid #C9D3DC;color:#2D475E;
 border-radius:5px;padding:9px 14px;font-weight:650;}
QPushButton#secondary:hover{background:#EEF3F7;}
QLabel#liveBadge{background:#E2F1E8;color:#287449;border-radius:8px;
 padding:8px 10px;font-size:11px;font-weight:700;}
QTableView{background:white;alternate-background-color:#F9FAFB;
 border:1px solid #DBE3E9;gridline-color:#EFF2F4;color:#253A4E;
 selection-background-color:#D6E5EF;selection-color:#183049;}
QHeaderView::section{background:#E9EFF3;border:0;border-bottom:1px solid #D2DDE5;
 border-right:1px solid #DEE6EC;color:#425B70;padding:10px;font-weight:700;}
QTextBrowser{background:white;border:none;font-size:12px;color:#26394B;}
QSplitter::handle{background:#E1E8EE;width:7px;}
"""
def escape(v):return html.escape("" if v is None else str(v))
def get(row,key):
    return row.get(key) if isinstance(row,dict) else getattr(row,key,None)
def text(row,key):return str(get(row,key) or "")
def money(v):
    try:return chr(36)+"{:,.0f}".format(float(v))
    except (ValueError,TypeError):return "—"
def percent(v):
    try:return "{:+.1f}%".format(float(v))
    except (ValueError,TypeError):return "—"
def section(name,subtitle=""):
    widget=QWidget();col=QVBoxLayout(widget);col.setContentsMargins(0,0,0,0);col.setSpacing(3)
    heading=QLabel(name);heading.setObjectName("heading");col.addWidget(heading)
    if subtitle:
        label=QLabel(subtitle);label.setObjectName("muted");col.addWidget(label)
    return widget
class Records(QAbstractTableModel):
    def __init__(self,fields,parent=None):
        super().__init__(parent);self.fields=fields;self.rows=[]
    def load(self,rows):
        self.beginResetModel();self.rows=list(rows);self.endResetModel()
    def rowCount(self,p=QModelIndex()):return 0 if p.isValid() else len(self.rows)
    def columnCount(self,p=QModelIndex()):return len(self.fields)
    def headerData(self,n,orientation,role=Qt.DisplayRole):
        if orientation==Qt.Horizontal and role==Qt.DisplayRole:return self.fields[n][1]
    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():return None
        row=self.rows[index.row()];key=self.fields[index.column()][0];value=get(row,key)
        if role==Qt.UserRole:
            if key in ("price","msrp","year","mileage","market_estimate","gap_pct",
                       "comp_count","employees_found","direct_emails_found",
                       "completeness_score","duplicate_count","issue_count"):
                try:return float(value)
                except (ValueError,TypeError):return -1e12
            return str(value or "").casefold()
        if role==Qt.DisplayRole:
            if key=="price" and get(row,"status")=="price needs verification":
                return "Price unverified"
            if key in ("price","msrp","market_estimate"):return money(value)
            if key=="gap_pct":return percent(value)
            if key=="mileage" and isinstance(value,int):return format(value,",")
            if key=="last_seen_utc" and value:
                try:
                    moment=datetime.fromisoformat(str(value))
                    if moment.tzinfo is None:
                        moment=moment.replace(tzinfo=timezone.utc)
                    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
                except (TypeError,ValueError):
                    return str(value)[:16]
            if key=="status" and value=="price needs verification":
                return "Review published price"
            if key=="review_status" and value=="unreviewed":
                return "Not reviewed"
            if key=="condition" and value:
                return {"certified":"CPO","new":"New","used":"Used"}.get(str(value),str(value))
            return str(value) if value is not None else ""
        if role==Qt.ForegroundRole and key=="status":
            if str(value or "").startswith(("Manually verified",)):
                return QBrush(QColor("#24744D"))
            if str(value or "").startswith(("Excluded","Manually rejected")):
                return QBrush(QColor("#A12D36"))
            if "review" in str(value or "").lower() or "unverified" in str(value or "").lower():
                return QBrush(QColor("#986728"))
        if role==Qt.ForegroundRole and key=="deal_rating":
            if str(value or "").startswith(("Great","Good","Indicative below")):
                return QBrush(QColor("#26744F"))
            if str(value or "").startswith(("Above","High","Price needs","Indicative above")):
                return QBrush(QColor("#A16A27"))
        if role==Qt.TextAlignmentRole and key in ("price","msrp","market_estimate","year","mileage","gap_pct","completeness_score","duplicate_count","issue_count"):
            return Qt.AlignRight|Qt.AlignVCenter
class PriceSort(QSortFilterProxyModel):
    def lessThan(self,a,b):
        x=a.data(Qt.UserRole);y=b.data(Qt.UserRole)
        if isinstance(x,(int,float)) and isinstance(y,(int,float)):return x<y
        return str(x or "")<str(y or "")
def table_setup(table,model):
    proxy=PriceSort(table);proxy.setSourceModel(model);table.setModel(proxy)
    table.setSortingEnabled(True);table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setWordWrap(False);table.setShowGrid(False)
    table.verticalHeader().hide();table.verticalHeader().setDefaultSectionSize(42)
    table.horizontalHeader().setMinimumSectionSize(58)
    table.horizontalHeader().setToolTip("Click a header to sort; right-click rows for actions")
    table.horizontalHeader().setStretchLastSection(True)
    for i,(_,_,w) in enumerate(model.fields):table.setColumnWidth(i,w)
    return proxy

class DealerAtlas(QMainWindow):
    INV=[
        ("year","YEAR",65),("make","MAKE",110),("model","MODEL",155),
        ("trim","TRIM",150),("price","ASKING PRICE",120),("msrp","MSRP",110),
        ("mileage","MILES",98),("status","LISTING STATUS",175),
        ("condition","TYPE",100),("deal_rating","MARKET SIGNAL",165),
        ("gap_pct","VS PEERS",90),("dealership","DEALERSHIP",230),
        ("city","CITY",120),("last_seen_utc","LAST SEEN (UTC)",145)
    ]
    DEALERS=[
        ("name","DEALERSHIP",255),("city","CITY",130),
        ("county","COUNTY",120),("brand","BRAND",120),("employees_found","STAFF",85),
        ("direct_emails_found","PUBLISHED EMAILS",135),
        ("scan_status","RESEARCH STATUS",225)
    ]
    PEOPLE=[
        ("name","EMPLOYEE",178),("title","POSITION",215),
        ("dealership","DEALERSHIP",224),("email","WORK EMAIL / CANDIDATE",230),
        ("review_status","STATUS",110)
    ]
    MARKET=[
        ("year","YEAR",65),("make","MAKE",115),("model","MODEL",155),
        ("price","ASKING",115),("market_estimate","PEER ESTIMATE",135),
        ("gap_pct","GAP",85),("deal_rating","MARKET SIGNAL",160),
        ("confidence","CONFIDENCE",115),("comp_count","COMPS",75),
        ("dealership","DEALERSHIP",225)
    ]
    def __init__(self):
        super().__init__()
        self.demo_mode=os.environ.get("DEALER_ATLAS_DEMO")=="1"
        self.repo=Repository(ROOT);self.intel=IntelligenceStore(ROOT)
        self.inventory=InventoryStore(ROOT);self.market=MarketEngine(ROOT)
        self.new_inventory=NewInventoryStore(ROOT)
        self.authorized_sales=AuthorizedSales(ROOT)
        self.email_inference=EmailInference(ROOT)
        self.inventory_intelligence=InventoryIntelligence(ROOT)
        self.vin_decoder=VINDecoder(ROOT)
        self.florida_registry=FloridaRegistry(ROOT)
        self.county_progress=CountyProgress(ROOT)
        self.workspace_store=WorkspaceStore(ROOT)
        self.quality_rows=[]
        self._inference_signature=None
        self.inferred=[];self.new_cars=[];self.used_cars=[];self.new_coverage=[]
        self.contact_store=ContactStore(ROOT);self.evidence=[]
        self.dealers=[];self.people=[];self.cars=[]
        self.profiles=[];self.groups=[];self.executives=[];self.coverage=[]
        self.page=0;self.selected_id=""
        self.setWindowTitle(
            "DEALER ATLAS PROFESSIONAL  |  SYNTHETIC DEMONSTRATION"
            if self.demo_mode else
            "DEALER ATLAS PROFESSIONAL  |  Florida Automotive Intelligence")
        self.prefs=QSettings("Kurtz Global Entertainment", "Dealer Atlas")
        self.resize(1600,980);self.setMinimumSize(1150,750)
        self.setStyleSheet(APP_QSS)
        self._build()
        self.reload()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.reload)
        self.timer.start(45000)
        self.setup_shortcuts()
        self.restore_workspace()
        self.statusBar().showMessage(
            "SYNTHETIC DATA ONLY  •  No real dealer information"
            if self.demo_mode else
            "LOCAL RESEARCH DATABASE  •  Sources and confidence shown per record",12000)
        if (not self.demo_mode and not self.prefs.value(
                "welcome/completed",False,type=bool) and
                "--self-test" not in sys.argv):
            QTimer.singleShot(350,self.show_welcome)

    def setup_shortcuts(self):
        self.shortcuts=[]
        for sequence,callback in (
            ("Meta+K",self.command_search),
            ("Ctrl+K",self.command_search),
            ("Meta+R",self.reload),
            ("Ctrl+R",self.reload),
            ("Meta+L",self.command_search),
        ):
            shortcut=QShortcut(QKeySequence(sequence),self)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)
        for number in range(1,10):
            shortcut=QShortcut(QKeySequence("Meta+"+str(number)),self)
            shortcut.activated.connect(lambda index=number-1:self.goto(index))
            self.shortcuts.append(shortcut)

    def restore_workspace(self):
        window=self.prefs.value("window/geometry")
        if window is not None:
            try:self.restoreGeometry(window)
            except (TypeError,ValueError):pass
        dealer_id=str(self.prefs.value("workspace/dealer","") or "")
        if dealer_id:
            self.select_scope(dealer_id)
        page=int(self.prefs.value("workspace/page",0) or 0)
        self.goto(min(max(0,page),8))
        if hasattr(self,"inv_type"):
            try:
                self.inv_type.setCurrentIndex(int(self.prefs.value("inventory/type",0) or 0))
                self.inv_fresh.setCurrentIndex(int(self.prefs.value("inventory/fresh",0) or 0))
                self.inv_order.setCurrentIndex(int(self.prefs.value("inventory/order",0) or 0))
            except (ValueError,TypeError,AttributeError):pass

    def closeEvent(self,event):
        self.prefs.setValue("window/geometry",self.saveGeometry())
        self.prefs.setValue("workspace/dealer",self.selected_id)
        self.prefs.setValue("workspace/page",self.page)
        if hasattr(self,"inv_type"):
            self.prefs.setValue("inventory/type",self.inv_type.currentIndex())
            self.prefs.setValue("inventory/fresh",self.inv_fresh.currentIndex())
            self.prefs.setValue("inventory/order",self.inv_order.currentIndex())
        self.prefs.sync()
        super().closeEvent(event)

    def select_scope(self,dealer_id):
        if not dealer_id:
            self.scope.setCurrentIndex(0)
            return True
        for i in range(self.scope.count()):
            if self.scope.itemData(i)==dealer_id:
                self.scope.setCurrentIndex(i)
                return True
        return False

    def command_search(self):
        dialog=CommandSearch(self)
        dialog.exec()

    def open_search_result(self,result):
        kind=result.get("kind")
        if kind=="dealer":
            if self.select_scope(result["id"]):
                self.goto(0)
                self.statusBar().showMessage("Opened dealership profile",9000)
        elif kind=="car":
            record=next((x for x in self.cars if x["id"]==result["id"]),None)
            if record is None:return
            self.select_scope(record["dealer_id"])
            self.clear_inventory_filters(keep_type=False)
            self.goto(1)
            self.inv_type.setCurrentIndex({
                "new":1,"used":2,"certified":3
            }.get(record.get("condition"),0))
            needle=record.get("vin") or record.get("stock") or record.get("model") or ""
            self.inv_search.setText(needle)
            self.focus_record(self.inv_table,self.inv_model,
                              lambda x:x.get("id")==record["id"])
            self.statusBar().showMessage(
                "Opened indexed vehicle and original dealer evidence",10000)
        elif kind in ("person","executive"):
            if kind=="person":
                self.select_scope(result["id"])
                self.people_kind.setCurrentIndex(1)
            else:
                self.select_scope("")
                self.people_kind.setCurrentIndex(2)
            self.goto(3)
            self.people_search.setText(result.get("name") or "")
            self.focus_record(self.people_table,self.people_model,
                              lambda x:text(x,"name")==result.get("name"))
        else:
            self.statusBar().showMessage("This search result is unavailable",10000)

    def focus_record(self,table,model,predicate):
        for i,row in enumerate(model.rows):
            if predicate(row):
                point=table.model().mapFromSource(model.index(i,0))
                if point.isValid():
                    table.selectRow(point.row())
                    table.scrollTo(point)
                    return True
        return False

    def clear_inventory_filters(self,keep_type=False):
        if not keep_type:self.inv_type.setCurrentIndex(0)
        for field in (self.inv_search,self.inv_max,self.year_from,
                      self.year_to,self.miles_max):
            field.clear()
        self.inv_make.setCurrentIndex(0)
        self.rating_filter.setCurrentIndex(0)
        self.inv_fresh.setCurrentIndex(0)
        self.statusBar().showMessage("Vehicle search filters cleared",6000)

    def goto_inventory_type(self,index):
        self.clear_inventory_filters()
        self.inv_type.setCurrentIndex(index)
        self.goto(1)

    def recent_price_reductions(self):
        import sqlite3
        conn=sqlite3.connect(ROOT/"dealership_research.sqlite3",timeout=15)
        try:
            sql="""
              SELECT DISTINCT vehicle_id FROM (
                SELECT vehicle_id,asking_price,
                       LAG(asking_price) OVER (
                         PARTITION BY vehicle_id ORDER BY observed_at
                       ) AS prior
                FROM (
                  SELECT vehicle_id,asking_price,
                         recorded_utc AS observed_at FROM inventory_price_history
                  UNION ALL
                  SELECT vehicle_id,asking_price,
                         observed_utc AS observed_at FROM new_inventory_price_history
                )
                WHERE asking_price IS NOT NULL
              ) WHERE prior IS NOT NULL AND asking_price < prior
            """
            return {r[0] for r in conn.execute(sql)}
        except sqlite3.DatabaseError:
            return set()
        finally:
            conn.close()

    def apply_inventory_sort(self,*_):
        if not hasattr(self,"inv_order"):
            return
        choices=(
            ("last_seen_utc",Qt.DescendingOrder),
            ("price",Qt.AscendingOrder),
            ("price",Qt.DescendingOrder),
            ("year",Qt.DescendingOrder),
            ("mileage",Qt.AscendingOrder),
            ("gap_pct",Qt.AscendingOrder),
        )
        key,direction=choices[self.inv_order.currentIndex()]
        for i,field in enumerate(self.INV):
            if field[0]==key:
                self.inv_table.sortByColumn(i,direction)
                break

    def copy_value(self,value,description="Value"):
        if value is None or str(value)=="":
            self.statusBar().showMessage("No "+description.lower()+" is published for this record",8000)
            return
        QApplication.clipboard().setText(str(value))
        self.statusBar().showMessage(description+" copied",7000)

    def open_source_url(self,url):
        if url and str(url).startswith(("https://","http://")):
            webbrowser.open(str(url))
            self.statusBar().showMessage("Opened original public source in browser",8000)
        else:
            self.statusBar().showMessage("No public source URL is available",8000)

    def inventory_context(self,position):
        index=self.inv_table.indexAt(position)
        if not index.isValid():return
        self.inv_table.selectRow(index.row())
        row=self.current_record(self.inv_table,self.inv_model)
        if not row:return
        menu=QMenu(self.inv_table)
        actions=[
            ("Open original vehicle listing",lambda:self.open_source_url(
                row.get("listing_url"))),
            ("Copy VIN",lambda:self.copy_value(row.get("vin"),"Vehicle VIN")),
            ("Copy stock number",lambda:self.copy_value(row.get("stock"),"Stock number")),
            ("Copy source link",lambda:self.copy_value(
                row.get("listing_url"),"Vehicle source link")),
            ("Open dealership profile",lambda:self.open_search_result(
                {"kind":"dealer","id":row["dealer_id"]})),
            ("Research notes",lambda:self.open_notes(
                "vehicle",row["id"],str(row.get("year",""))+" "+str(row.get("make",""))+" "+str(row.get("model","")))),
        ]
        for label,func in actions:
            menu.addAction(label).triggered.connect(func)
        menu.exec(self.inv_table.viewport().mapToGlobal(position))

    def dealer_context(self,position):
        index=self.dealer_table.indexAt(position)
        if not index.isValid():return
        self.dealer_table.selectRow(index.row())
        row=self.current_record(self.dealer_table,self.dealer_model)
        if not row:return
        menu=QMenu(self.dealer_table)
        menu.addAction("Open dealership profile").triggered.connect(
            lambda:self.open_search_result({"kind":"dealer","id":row.id}))
        menu.addAction("Research notes").triggered.connect(
            lambda:self.open_notes("dealer",row.id,row.name))
        menu.addAction("Open dealership website").triggered.connect(
            lambda:self.open_source_url(row.website))
        menu.addAction("Copy website").triggered.connect(
            lambda:self.copy_value(row.website,"Dealership website"))
        menu.exec(self.dealer_table.viewport().mapToGlobal(position))

    def people_context(self,position):
        index=self.people_table.indexAt(position)
        if not index.isValid():return
        self.people_table.selectRow(index.row())
        row=self.current_record(self.people_table,self.people_model)
        if not row:return
        predicted=text(row,"type")=="Inferred work email"
        menu=QMenu(self.people_table)
        menu.addAction(
            "Copy PREDICTED address (unverified)" if predicted else
            "Copy published work email").triggered.connect(
                lambda:self.copy_value(text(row,"email"),
                    "Unverified inferred email" if predicted else "Published work email"))
        menu.addAction("Copy employee name").triggered.connect(
            lambda:self.copy_value(text(row,"name"),"Employee name"))
        source=text(row,"source_urls").split(" | ")[0]
        if source.startswith(("https://","http://")):
            menu.addAction("View original evidence").triggered.connect(
                lambda:self.open_source_url(source))
        dealer_id=text(row,"dealer_id")
        if dealer_id:
            menu.addAction("Open dealership").triggered.connect(
                lambda:self.open_search_result({"kind":"dealer","id":dealer_id}))
        menu.exec(self.people_table.viewport().mapToGlobal(position))

    def btn(self,label,callback,kind="secondary"):
        b=QPushButton(label.replace("&","&&"));b.setObjectName(kind)
        b.setCursor(Qt.PointingHandCursor);b.clicked.connect(callback)
        if self.demo_mode and label in (
            "MANUAL REFRESH NOW","REFRESH NOW","DISCOVER FLORIDA DEALERS",
            "RETRY INCOMPLETE COUNTIES","RESEARCH PUBLIC EMAILS",
            "IMPORT AUTHORIZED SALES CSV","IMPORT OFFICIAL DEALER CSV",
            "IMPORT INVENTORY CSV","IMPORT PUBLIC SOURCE LIST",
            "DECODE 15 VINS"):
            b.setEnabled(False)
            b.setToolTip("Disabled because this is a synthetic demonstration.")
        return b
    def panel(self,title=None,sub=""):
        frame=QFrame();frame.setObjectName("panel")
        layout=QVBoxLayout(frame);layout.setContentsMargins(18,17,18,17)
        layout.setSpacing(10)
        if title:layout.addWidget(section(title,sub))
        return frame,layout
    def page_container(self):
        widget=QWidget();widget.setObjectName("page")
        layout=QVBoxLayout(widget);layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(15);self.stack.addWidget(widget)
        return layout
    def grid(self,layout,fields):
        table=QTableView();model=Records(fields,self)
        table_setup(table,model);layout.addWidget(table,1)
        return table,model
    def _build(self):
        base=QWidget();base.setObjectName("base");self.setCentralWidget(base)
        whole=QHBoxLayout(base);whole.setContentsMargins(0,0,0,0);whole.setSpacing(0)
        side=QFrame();side.setObjectName("sidebar");side.setFixedWidth(228);whole.addWidget(side)
        nav=QVBoxLayout(side);nav.setContentsMargins(0,0,0,0);nav.setSpacing(0)
        brand=QFrame();brand.setObjectName("brand")
        bl=QVBoxLayout(brand);bl.setContentsMargins(21,25,12,26);bl.setSpacing(6)
        x=QLabel("DEALER ATLAS");x.setObjectName("brandTitle");bl.addWidget(x)
        x=QLabel("AUTOMOTIVE INTELLIGENCE");x.setObjectName("brandSub");bl.addWidget(x)
        nav.addWidget(brand)
        x=QLabel("  INTELLIGENCE WORKSPACE");x.setObjectName("navLabel")
        x.setContentsMargins(18,22,0,10);nav.addWidget(x)
        self.nav_buttons=[]
        nav_labels=(
            "01    Network overview","02    Vehicle inventory",
            "03    Dealership directory","04    People & leadership",
            "05    Market intelligence","06    Collection operations",
            "07    Data quality & sources",
            "08    Florida statewide coverage",
            "09    Research center")
        for i,label in enumerate(nav_labels):
            if i in (3,5):
                eyebrow=QLabel("  "+"PEOPLE & PRICING" if i==3 else
                               "  " +"SYSTEM OPERATIONS")
                eyebrow.setObjectName("navLabel")
                eyebrow.setContentsMargins(18,22,0,8)
                nav.addWidget(eyebrow)
            b=QPushButton(label.replace("&","&&"));b.setObjectName("nav");b.setCheckable(True)
            b.setMinimumHeight(45)
            b.clicked.connect(lambda checked=False,index=i:self.goto(index))
            b.setToolTip("Open "+label[6:].strip()+"    ⌘"+str(i+1))
            nav.addWidget(b);self.nav_buttons.append(b)
        nav.addStretch(1)
        footer=QLabel("DEALER ATLAS   /   4.0\n\nFLORIDA  ·  67 COUNTIES\nSOURCE-ATTRIBUTED RESEARCH")
        footer.setObjectName("navFooter");footer.setContentsMargins(20,0,0,25)
        nav.addWidget(footer)

        content=QWidget();content.setObjectName("base")
        cl=QVBoxLayout(content);cl.setContentsMargins(0,0,0,0);cl.setSpacing(0)
        whole.addWidget(content,1)
        top=QFrame();top.setObjectName("header")
        tl=QHBoxLayout(top);tl.setContentsMargins(16,15,16,15);tl.setSpacing(10)
        h=QWidget();hv=QVBoxLayout(h);hv.setContentsMargins(0,0,0,0);hv.setSpacing(3)
        x=QLabel("DEALER ATLAS    /    RESEARCH OPERATIONS");x.setObjectName("eyebrow");hv.addWidget(x)
        self.title=QLabel("Overview");self.title.setObjectName("title");hv.addWidget(self.title)
        self.subtitle=QLabel("Live public-source dealership research.");self.subtitle.setObjectName("subtitle")
        self.subtitle.setWordWrap(True)
        hv.addWidget(self.subtitle);tl.addWidget(h,1)
        self.global_search=self.btn("Global search   ⌘K",
                                    self.command_search,"command")
        self.global_search.setFixedWidth(174)
        self.global_search.setToolTip(
            "Search statewide dealerships, vehicles, staff and dealer groups (⌘K)")
        tl.addWidget(self.global_search)
        tl.addWidget(self.btn("HELP",self.show_welcome,"quiet"))
        ds=QWidget();dl=QVBoxLayout(ds);dl.setContentsMargins(0,0,0,0);dl.setSpacing(2)
        x=QLabel("DEALERSHIP SCOPE");x.setObjectName("navLabel");x.setStyleSheet("color:#617385")
        dl.addWidget(x)
        self.scope=QComboBox();self.scope.setEditable(True)
        self.scope.setInsertPolicy(QComboBox.NoInsert)
        self.scope.setMinimumWidth(195);self.scope.setMaximumWidth(330)
        self.scope.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.scope.completer().setFilterMode(Qt.MatchContains)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        dl.addWidget(self.scope);tl.addWidget(ds)
        self.badge=QLabel("LOCAL DATA");self.badge.setObjectName("liveBadge")
        self.badge.setToolTip("Locally indexed public research; listings may need reconfirmation")
        tl.addWidget(self.badge);cl.addWidget(top)

        inner=QWidget();inner.setObjectName("base")
        iv=QVBoxLayout(inner);iv.setContentsMargins(24,17,24,18);iv.setSpacing(12)
        cl.addWidget(inner,1)
        kpis=QFrame();kpis.setObjectName("kpis")
        k=QHBoxLayout(kpis);k.setContentsMargins(14,12,14,12)
        self.metrics=[]
        for caption in ("DEALER CANDIDATES","NEW INVENTORY","USED + CPO","STAFF RECORDS","PRICED ADS","PUBLISHED EMAILS"):
            box=QWidget();v=QVBoxLayout(box);v.setSpacing(3);v.setContentsMargins(7,0,7,0)
            value=QLabel("—");value.setObjectName("kpiValue");v.addWidget(value)
            y=QLabel(caption);y.setObjectName("kpiLabel");v.addWidget(y)
            k.addWidget(box,1);self.metrics.append(value)
        iv.addWidget(kpis)
        self.stack=QStackedWidget();iv.addWidget(self.stack,1)
        self.build_overview();self.build_inventory();self.build_dealers()
        self.build_people();self.build_market();self.build_feed()
        self.build_quality()
        self.build_florida()
        self.build_research()
        self.goto(0)

    def show_welcome(self):
        dialog=WelcomeDialog(ROOT,self)
        if dialog.exec()!=dialog.Accepted:
            return
        self.prefs.setValue("welcome/completed",True)
        self.prefs.sync()
        if dialog.choice=="demo":
            self.launch_workspace(demo=True)
        elif dialog.choice=="folder":
            self.prefs.setValue("data/directory",dialog.folder)
            self.prefs.sync()
            self.launch_workspace(folder=dialog.folder)
        else:
            self.statusBar().showMessage(
                "Private local research workspace ready. Use Command-K to search.",12000)

    def launch_workspace(self,demo=False,folder=None):
        if getattr(sys,"frozen",False):
            command=[sys.executable]
        else:
            executable=HERE/".venv"/"bin"/"python"
            command=[str(executable if executable.exists() else
                         Path(sys.executable)),str(HERE/"studio_pro.py")]
        env=os.environ.copy()
        env.pop("DEALER_ATLAS_DEMO",None)
        if demo:
            command.append("--demo")
            env["DEALER_ATLAS_DEMO"]="1"
            env.pop("DEALER_ATLAS_DATA_DIR",None)
        if folder:
            command.extend(["--data-dir",str(folder)])
            env["DEALER_ATLAS_DATA_DIR"]=str(folder)
        try:
            subprocess.Popen(command,cwd=HERE,env=env,
                             stdin=subprocess.DEVNULL,start_new_session=True)
            QApplication.instance().quit()
        except OSError as exc:
            QMessageBox.warning(self,"Cannot open workspace",str(exc))

    def worker_command(self,module,*args):
        allowed={"inventory_service","inventory_crawl","new_inventory",
                 "florida_discovery","vin_enrichment","contact_discovery",
                 "pricing_validation","local_api"}
        if module not in allowed:
            raise ValueError("Unsupported background worker.")
        if getattr(sys,"frozen",False):
            return [sys.executable,"--worker",module,*map(str,args)]
        executable=HERE/".venv"/"bin"/"python"
        return [str(executable if executable.exists() else
                    Path(sys.executable)),str(HERE/(module+".py")),*map(str,args)]

    def follow_selected_dealer(self):
        dealer=self.selected_dealer()
        if not dealer:
            QMessageBox.information(self,"Select a dealership",
                "Choose a specific dealership before creating a watchlist.")
            return
        self.research_center.follow_dealer(dealer)

    def import_inventory_csv(self):
        if self.demo_mode:
            QMessageBox.information(self,"Demo mode","Import is disabled for synthetic sample data.")
            return
        dealer=self.selected_dealer()
        if not dealer:
            QMessageBox.information(self,"Choose a dealership",
                "First select the dealership that supplied or authorized the inventory file.")
            return
        filepath,_=QFileDialog.getOpenFileName(
            self,"Choose authorized inventory feed",str(ROOT),"CSV Files (*.csv)")
        if not filepath:return
        approval=QMessageBox.question(
            self,"Confirm permission to use the data",
            "Confirm that this file is a dealer-authorized or otherwise "
            "lawfully obtained inventory feed for "+dealer.name+
            ". Only inventory fields are imported; unrelated columns are ignored. "
            "Original vehicle listing URLs are required.",
            QMessageBox.Yes|QMessageBox.No)
        if approval!=QMessageBox.Yes:return
        try:
            result=import_authorized_inventory(ROOT,dealer.id,filepath)
            self.reload()
            QMessageBox.information(
                self,"Inventory feed imported",
                str(result["accepted"])+" listings accepted; "+
                str(result["rejected"])+" rejected after validation. "
                "No customer columns were stored.")
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"Inventory import failed",str(exc))

    def build_research(self):
        v=self.page_container()
        self.research_center=ResearchCenter(self)
        v.addWidget(self.research_center,1)

    def build_overview(self):
        v=self.page_container()
        hero=QFrame();hero.setObjectName("hero")
        hl=QHBoxLayout(hero);hl.setContentsMargins(24,22,24,22)
        h=QVBoxLayout();h.setSpacing(6)
        x=QLabel("DEALERSHIP PROFILE  /  RESEARCH HUB");x.setObjectName("heroEyebrow")
        h.addWidget(x)
        self.overview_name=QLabel("Florida dealership research network")
        self.overview_name.setObjectName("heroTitle");h.addWidget(self.overview_name)
        self.overview_desc=QLabel("Browse Florida dealership records or select a dealership to inspect its public profile")
        self.overview_desc.setObjectName("heroSub");h.addWidget(self.overview_desc)
        hl.addLayout(h,1)
        hl.addWidget(self.btn("FOLLOW DEALER",self.follow_selected_dealer))
        hl.addWidget(self.btn("NOTES",self.dealership_notes))
        hl.addWidget(self.btn("EXPORT DOSSIER",self.export_dealership_dossier))
        hl.addWidget(self.btn("IMPORT AUTHORIZED SALES CSV",self.import_sales_csv))
        hl.addWidget(self.btn("EXPLORE INVENTORY",lambda:self.goto(1),"primary"))
        v.addWidget(hero)
        quick=QHBoxLayout();quick.setSpacing(8)
        quick_label=QLabel("QUICK ACCESS");quick_label.setObjectName("chipLabel")
        quick.addWidget(quick_label)
        for caption,callback in (
            ("NEW VEHICLES",lambda:self.goto_inventory_type(1)),
            ("USED VEHICLES",lambda:self.goto_inventory_type(2)),
            ("CERTIFIED CPO",lambda:self.goto_inventory_type(3)),
            ("EMPLOYEES",lambda:self.goto(3)),
            ("SOURCE AUDIT",lambda:self.goto(6)),
            ("RESEARCH CENTER",lambda:self.goto(8))
        ):
            quick.addWidget(self.btn(caption,callback,"quiet"))
        quick.addStretch()
        v.addLayout(quick)
        split=QSplitter(Qt.Horizontal)
        a,al=self.panel("Dealership & Business Information",
                        "Published contact details and documented business facts")
        self.overview_profile=QTextBrowser();self.overview_profile.setOpenExternalLinks(True)
        al.addWidget(self.overview_profile,1);split.addWidget(a)
        b,bl=self.panel("Inventory, People & Sales Intelligence",
                        "Observed advertising activity; transaction data shown only when authorized")
        self.overview_summary=QTextBrowser();self.overview_summary.setOpenExternalLinks(True)
        bl.addWidget(self.overview_summary,1);split.addWidget(b)
        split.setSizes([750,430]);v.addWidget(split,1)

    def build_inventory(self):
        v=self.page_container()
        bar=QHBoxLayout()
        bar.addWidget(section("New, Used & Certified Pre-Owned",
                     "Advertised inventory, original sources and comparable asking prices"),1)
        bar.addWidget(self.btn("COMPARE VEHICLES",self.compare_selected))
        bar.addWidget(self.btn("REFRESH NOW",self.refresh_now,"primary"))
        v.addLayout(bar)
        f,fl=self.panel()
        filters=QHBoxLayout();filters.setSpacing(9)
        self.inv_search=QLineEdit();self.inv_search.setPlaceholderText("Search vehicle, VIN, stock number or dealership…")
        filters.addWidget(self.inv_search,3)
        self.inv_type=QComboBox();self.inv_type.addItems(("All inventory","New","Used","Certified pre-owned"))
        filters.addWidget(self.inv_type,1)
        self.inv_make=QComboBox();self.inv_make.addItem("All makes");filters.addWidget(self.inv_make,1)
        self.inv_max=QLineEdit();self.inv_max.setPlaceholderText("Max price")
        self.inv_max.setMaximumWidth(110);filters.addWidget(self.inv_max)
        fl.addLayout(filters)
        extras=QHBoxLayout();extras.setSpacing(9)
        self.year_from=QLineEdit();self.year_from.setPlaceholderText("Year from")
        self.year_from.setMaximumWidth(118);extras.addWidget(self.year_from)
        self.year_to=QLineEdit();self.year_to.setPlaceholderText("Year to")
        self.year_to.setMaximumWidth(118);extras.addWidget(self.year_to)
        self.miles_max=QLineEdit();self.miles_max.setPlaceholderText("Max mileage")
        self.miles_max.setMaximumWidth(145);extras.addWidget(self.miles_max)
        self.rating_filter=QComboBox()
        self.rating_filter.addItems(("All market signals","Great asking price",
                                     "Good asking price","Near market",
                                     "Indicative below peers","Not rated"))
        extras.addWidget(self.rating_filter,1)
        extras.addWidget(self.btn("EXPORT RESULTS",self.export_inventory))
        fl.addLayout(extras)
        views=QHBoxLayout();views.setSpacing(9)
        label=QLabel("SOURCE FRESHNESS");label.setObjectName("chipLabel")
        views.addWidget(label)
        self.inv_fresh=QComboBox()
        self.inv_fresh.addItems((
            "All listings","Observed in past 24 hours","Observed in past 48 hours",
            "Observed price reductions","Price requires verification",
            "Not observed in past 48 hours"))
        self.inv_fresh.setMinimumWidth(185)
        views.addWidget(self.inv_fresh)
        label=QLabel("SORT VIEW");label.setObjectName("chipLabel")
        views.addWidget(label)
        self.inv_order=QComboBox()
        self.inv_order.addItems((
            "Newest observations","Lowest asking price","Highest asking price",
            "Newest model year","Lowest mileage","Lowest price relative to peers"))
        self.inv_order.setMinimumWidth(190)
        views.addWidget(self.inv_order)
        views.addStretch(1)
        views.addWidget(self.btn("IMPORT INVENTORY CSV",self.import_inventory_csv,"quiet"))
        views.addWidget(self.btn("SAVE VIEW",self.save_inventory_view,"quiet"))
        views.addWidget(self.btn("OPEN SAVED VIEW",self.open_saved_inventory_view,"quiet"))
        views.addWidget(self.btn("CLEAR FILTERS",self.clear_inventory_filters,"quiet"))
        fl.addLayout(views)
        v.addWidget(f)
        for control,signal in ((self.inv_search,self.inv_search.textChanged),
                               (self.inv_type,self.inv_type.currentIndexChanged),
                               (self.inv_make,self.inv_make.currentIndexChanged),
                               (self.inv_max,self.inv_max.textChanged)):
            signal.connect(self.update_inventory)
        for field in (self.year_from,self.year_to,self.miles_max):
            field.textChanged.connect(self.update_inventory)
        self.rating_filter.currentIndexChanged.connect(self.update_inventory)
        self.inv_fresh.currentIndexChanged.connect(self.update_inventory)
        self.inv_order.currentIndexChanged.connect(self.apply_inventory_sort)
        split=QSplitter(Qt.Horizontal)
        area=QWidget();av=QVBoxLayout(area);av.setContentsMargins(0,0,0,0)
        self.inv_count=QLabel("");self.inv_count.setObjectName("muted");av.addWidget(self.inv_count)
        self.inv_table,self.inv_model=self.grid(av,self.INV)
        self.inv_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.inv_table.setToolTip("Use Command-click to select two or three vehicles, then Compare Vehicles.")
        self.inv_table.selectionModel().selectionChanged.connect(self.vehicle_selected)
        self.inv_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.inv_table.customContextMenuRequested.connect(self.inventory_context)
        split.addWidget(area)
        detail,dl=self.panel("Vehicle detail & market comparison")
        detail.setMinimumWidth(290);detail.setMaximumWidth(395)
        self.inv_detail=QTextBrowser();self.inv_detail.setOpenExternalLinks(True)
        dl.addWidget(self.inv_detail,1);split.addWidget(detail)
        split.setSizes([900,360]);v.addWidget(split,1)

    def build_dealers(self):
        v=self.page_container();bar=QHBoxLayout()
        bar.addWidget(section("Dealership Directory",
                      "Search dealership candidates; double-click to view verified and unverified business details"),1)
        self.dealer_search=QLineEdit();self.dealer_search.setPlaceholderText("Search dealership, city or manufacturer…")
        bar.addWidget(self.dealer_search)
        self.county_filter=QComboBox()
        self.county_filter.addItems(["All Florida counties"]+list(FLORIDA_COUNTIES)+["County not established"])
        self.county_filter.setMinimumWidth(185)
        self.county_filter.currentIndexChanged.connect(self.update_dealers)
        bar.addWidget(self.county_filter)
        v.addLayout(bar)
        self.dealer_search.textChanged.connect(self.update_dealers)
        self.dealer_table,self.dealer_model=self.grid(v,self.DEALERS)
        self.dealer_table.doubleClicked.connect(self.open_dealer)
        self.dealer_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.dealer_table.customContextMenuRequested.connect(self.dealer_context)

    def build_people(self):
        v=self.page_container();bar=QHBoxLayout()
        bar.addWidget(section("Employees, Leadership & Contact Research",
                      "Source-backed professional contacts, leadership records and clearly labeled email predictions"),1)
        self.people_kind=QComboBox()
        self.people_kind.addItems(("All contacts","Dealership employees","Dealership group executives",
                                   "Published work emails","Evidence needing review",
                                   "Inferred email candidates (unverified)"))
        self.people_kind.currentIndexChanged.connect(self.update_people)
        bar.addWidget(self.people_kind)
        self.people_search=QLineEdit();self.people_search.setPlaceholderText("Search name, position, dealership or work email…")
        bar.addWidget(self.people_search)
        bar.addWidget(self.btn("RESEARCH PUBLIC EMAILS",self.research_emails,"primary"))
        v.addLayout(bar)
        self.people_search.textChanged.connect(self.update_people)
        split=QSplitter(Qt.Horizontal)
        area=QWidget();av=QVBoxLayout(area);av.setContentsMargins(0,0,0,0)
        self.people_table,self.people_model=self.grid(av,self.PEOPLE)
        self.people_table.selectionModel().selectionChanged.connect(self.person_selected)
        self.people_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.people_table.customContextMenuRequested.connect(self.people_context)
        split.addWidget(area)
        detail,dl=self.panel("Contact Profile & Sources")
        detail.setMinimumWidth(280);detail.setMaximumWidth(360)
        self.people_detail=QTextBrowser();self.people_detail.setOpenExternalLinks(True)
        dl.addWidget(self.people_detail,1)
        action=QHBoxLayout()
        self.confirm_evidence_button=self.btn(
            "CONFIRM EVIDENCE",lambda:self.review_evidence("confirmed"))
        self.reject_evidence_button=self.btn(
            "REJECT EVIDENCE",lambda:self.review_evidence("incorrect"))
        action.addWidget(self.confirm_evidence_button)
        action.addWidget(self.reject_evidence_button)
        dl.addLayout(action)
        split.addWidget(detail)
        split.setSizes([960,300]);v.addWidget(split,1)
        tools=QHBoxLayout()
        tools.addWidget(self.btn("GENERATE EMAIL PATTERNS",self.rebuild_predictions))
        tools.addWidget(self.btn("EXPORT WORK EMAILS",self.export_work_emails))
        tools.addWidget(self.btn("IMPORT PUBLIC SOURCE LIST",self.research_source_csv))
        tools.addWidget(self.btn("OPEN CONTACT EVIDENCE",lambda:
                     self.open_file(ROOT/"contact_evidence.csv")))
        tools.addWidget(self.btn("OPEN RESEARCH LOG",lambda:
                     self.open_file(ROOT/"contact_discovery.log")))
        tools.addStretch()
        v.addLayout(tools)

    def build_market(self):
        v=self.page_container();bar=QHBoxLayout()
        bar.addWidget(section("Market Pricing Intelligence",
                      "Comparisons use advertised asking prices, not completed-sale valuations"),1)
        self.market_type=QComboBox()
        self.market_type.addItems(("Medium & high confidence","All peer comparisons","Below-peer listings"))
        self.market_type.currentIndexChanged.connect(self.update_market)
        bar.addWidget(self.market_type);v.addLayout(bar)
        split=QSplitter(Qt.Horizontal)
        area=QWidget();av=QVBoxLayout(area);av.setContentsMargins(0,0,0,0)
        self.market_table,self.market_model=self.grid(av,self.MARKET)
        self.market_table.selectionModel().selectionChanged.connect(self.market_selected)
        split.addWidget(area)
        detail,dl=self.panel("Pricing Evidence & Comparables")
        detail.setMinimumWidth(290);detail.setMaximumWidth(380)
        self.market_detail=QTextBrowser();self.market_detail.setOpenExternalLinks(True)
        dl.addWidget(self.market_detail,1);split.addWidget(detail)
        split.setSizes([960,310]);v.addWidget(split,1)

    def build_feed(self):
        v=self.page_container()
        hero=QFrame();hero.setObjectName("hero")
        hl=QHBoxLayout(hero);hl.setContentsMargins(24,23,24,23)
        stack=QVBoxLayout()
        x=QLabel("AUTOMATED NEW / USED / CPO INVENTORY");x.setObjectName("heroEyebrow");stack.addWidget(x)
        x=QLabel("Three scheduled refreshes daily");x.setObjectName("heroTitle");stack.addWidget(x)
        x=QLabel("08:00 AM   •   02:00 PM   •   08:00 PM  —  Eastern");x.setObjectName("heroSub")
        stack.addWidget(x);hl.addLayout(stack,1)
        hl.addWidget(self.btn("MANUAL REFRESH NOW",self.refresh_now,"primary"))
        v.addWidget(hero)
        panel,pl=self.panel("Research Collection Operations",
                            "Source-aware collection; inaccessible or disallowed websites are skipped.")
        self.feed_detail=QTextBrowser();self.feed_detail.setOpenExternalLinks(True)
        pl.addWidget(self.feed_detail,1);v.addWidget(panel,1)
        row=QHBoxLayout()
        row.addWidget(self.btn("RECALCULATE MARKET",self.reprice))
        row.addWidget(self.btn("ENABLE DAILY SCHEDULE",lambda:self.configure_schedule(True)))
        row.addWidget(self.btn("DISABLE DAILY SCHEDULE",lambda:self.configure_schedule(False)))
        row.addWidget(self.btn("OPEN INVENTORY REPORT",lambda:self.open_file(ROOT/"used_vehicles.csv")))
        row.addWidget(self.btn("OPEN COLLECTION LOG",lambda:self.open_file(ROOT/"inventory_service.log")))
        row.addStretch();v.addLayout(row)

    def build_quality(self):
        v=self.page_container()
        bar=QHBoxLayout()
        bar.addWidget(section(
            "Dealership Verification & Data Quality",
            "Review incomplete records, possible duplicates and source evidence without deleting existing data"),1)
        bar.addWidget(self.btn("RUN QUALITY AUDIT",self.reaudit,"primary"))
        v.addLayout(bar)

        panel,pl=self.panel()
        self.quality_summary=QTextBrowser()
        self.quality_summary.setOpenExternalLinks(True)
        self.quality_summary.setMinimumHeight(145)
        self.quality_summary.setMaximumHeight(215)
        self.quality_summary.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pl.addWidget(self.quality_summary)
        v.addWidget(panel)

        controls=QHBoxLayout()
        self.quality_search=QLineEdit()
        self.quality_search.setPlaceholderText("Search dealership, evidence status, city, or source warning…")
        controls.addWidget(self.quality_search,1)
        controls.addWidget(self.btn("OPEN AUDIT CSV",
                                    lambda:self.open_file(ROOT/"dealer_quality_audit.csv")))
        controls.addWidget(self.btn("VIN OVERLAPS",
                                    lambda:self.open_file(ROOT/"vin_overlap_audit.csv")))
        controls.addWidget(self.btn("VALIDATE PRICING",self.validate_pricing))
        controls.addWidget(self.btn("CHECK EMAIL PATTERNS",self.validate_email_patterns))
        controls.addWidget(self.btn("DECODE 15 VINS",self.decode_vin_batch))
        v.addLayout(controls)
        self.quality_search.textChanged.connect(self.update_quality)

        split=QSplitter(Qt.Horizontal)
        area=QWidget()
        av=QVBoxLayout(area);av.setContentsMargins(0,0,0,0)
        columns=[
            ("name","DEALERSHIP",250),("city","CITY",115),
            ("status","VERIFICATION STATUS",280),
            ("completeness_score","FIELDS / 100",95),
            ("duplicate_count","DUPES",70),
            ("issue_count","ISSUES",65)
        ]
        self.quality_table,self.quality_model=self.grid(av,columns)
        self.quality_table.selectionModel().selectionChanged.connect(self.quality_selected)
        self.quality_table.doubleClicked.connect(self.open_quality_dealer)
        split.addWidget(area)
        detail,dl=self.panel("Dealer source review")
        detail.setMinimumWidth(330);detail.setMaximumWidth(420)
        self.quality_detail=QTextBrowser()
        self.quality_detail.setOpenExternalLinks(True)
        dl.addWidget(self.quality_detail,1)
        review=QVBoxLayout()
        review.addWidget(self.btn("VERIFY FRANCHISE WITH SOURCE",
                                  self.verify_quality_dealer))
        review.addWidget(self.btn("FLAG AS NON-FRANCHISE CANDIDATE",
                                  lambda:self.review_quality_dealer("not-a-franchise")))
        dl.addLayout(review)
        split.addWidget(detail)
        split.setSizes([950,345])
        v.addWidget(split,1)

    def update_quality(self,*_):
        if not hasattr(self,"quality_model"):
            return
        from collections import Counter
        stats=self.inventory_intelligence.summary()
        decoded=self.vin_decoder.summary()
        validation={}
        source=ROOT/"pricing_validation.json"
        if source.exists():
            try:validation=json.loads(source.read_text())
            except (OSError,ValueError):pass
        quality_html=(
           "<h3>PUBLIC SOURCE COVERAGE — not a certification of dealership identity</h3>"
           "<table width='100%' cellspacing='0' cellpadding='7'><tr>"
           "<td><b>"+str(stats["dealers"])+"</b> dealer records audited</td>"
           "<td><b>"+str(stats["vin_coverage_pct"])+"%</b> VIN coverage</td>"
           "<td><b>"+str(stats["fresh_pct"])+"%</b> listings observed within 48 h</td>"
           "<td><b>"+str(stats["invalid_price_count"])+"</b> suspect asking prices</td>"
           "</tr><tr>"
           "<td>"+str(stats["duplicate_dealer_name_city_records"])+
           " dealer records flagged as potential duplicates</td>"
           "<td>"+str(stats["same_vin_multiple_dealers_or_types"])+
           " VINs on more than one listing</td>"
           "<td>"+str(stats["same_store_new_used_conflict"])+
           " same-store new/used VIN conflicts</td>"
           "<td>"+str(stats["historical_observations"])+
           " recorded or imported price observations</td>"
           "</tr></table>"
           "<p><small>Dealer completeness scores measure available fields only; "
           "they do not establish authenticity, franchise rights or accuracy. "
           "Multiple listings of one VIN do not prove a transfer or sale.</small></p>"
        )
        email_report={}
        email_path=ROOT/"email_pattern_validation.json"
        if email_path.exists():
            try:email_report=json.loads(email_path.read_text())
            except (OSError,ValueError):pass
        if validation:
            quality_html+=(
              "<hr/><b>Leave-one-dealer-out asking-price validation:</b> "+
              escape(validation.get("coverage_pct","—"))+
              "% comparison coverage; median absolute asking-price difference "+
              escape(validation.get("median_absolute_pct_error_all","—"))+
              "% vs peer-median baseline "+
              escape(validation.get("baseline_median_abs_pct_error","—"))+
              "%. <b>Not sold-price accuracy.</b> "+
              str(validation.get("medium_high_evaluated",0))+
              " medium/high-confidence checked records."
            )
        if email_report:
            quality_html+=(
                "<p><b>Published-email pattern holdout:</b> "+
                escape(email_report.get("top_one_pattern_reproduced_pct","—"))+
                "% top-pattern match on "+
                str(email_report.get("received_at_least_one_prediction",0))+
                " hidden, already-published emails; "+
                escape(email_report.get("top_two_reproduced_pct","—"))+
                "% with either of the top two patterns. <b>Not a test of "
                "whether an inferred mailbox actually exists.</b></p>"
            )
        quality_html+=("<p><small>NHTSA technical VIN records cached: "+
                       escape(sum(decoded.values()))+
                       ". NHTSA decodes vehicle specifications; it does not "
                       "check accidents, ownership or condition.</small></p>")
        self.quality_summary.setHtml(quality_html)

        all_dealers={d.id:d for d in self.repo.dealers()}
        query=self.quality_search.text().casefold().strip()
        rows=[]
        for item in self.quality_rows:
            dealer=all_dealers.get(item["dealer_id"])
            if not dealer:
                continue
            if self.selected_id and dealer.id!=self.selected_id:
                continue
            record={
                "dealer_id":dealer.id,"name":dealer.name,
                "city":dealer.city,"website":dealer.website,
                "brand":dealer.brand,"status":item["status"],
                "completeness_score":item["completeness_score"],
                "duplicate_count":item["duplicate_count"],
                "issue_count":len(item["reasons"]),
                "reasons":item["reasons"],
                "latest_new_utc":item.get("latest_new_utc"),
                "latest_used_utc":item.get("latest_used_utc"),
                "review_url":item.get("review_url") or "",
                "review_note":item.get("review_note") or "",
                "reviewed_utc":item.get("reviewed_utc") or ""
            }
            if query and query not in " ".join(str(record.get(k) or "")
                          for k in ("name","city","brand","status","website",
                                    "reasons")).casefold():
                continue
            rows.append(record)
        self.fill_table(self.quality_table,self.quality_model,rows)
        self.quality_selected()

    def quality_selected(self,*_):
        row=self.current_record(self.quality_table,self.quality_model)
        if not row:
            self.quality_detail.setHtml(
                "<h3>Dealer source review</h3><p>Select a dealership to inspect "
                "coverage, identity issues and evidence.</p>")
            return
        html=("<h2>"+escape(row["name"])+"</h2><p>"+escape(row["city"])+
              " / "+escape(row["brand"])+"</p><p><b>"+escape(row["status"])+
              "</b><br/>Record completeness: "+
              str(row["completeness_score"])+"/100 — not a verification probability</p>")
        html+="<h3>Audit findings</h3>"
        for issue in row["reasons"]:
            html+="<p>• "+escape(issue)+"</p>"
        if not row["reasons"]:
            html+="<p>No basic record completeness warnings.</p>"
        url=row["website"] or ""
        if url.startswith(("https://","http://")):
            html+="<p><a href='"+escape(url)+"'>Open published dealership website</a></p>"
        if row.get("review_url"):
            html+=("<p><b>Manual reviewer evidence:</b> "+
                   "<a href='"+escape(row["review_url"])+"'>"+
                   escape(row["review_url"])+"</a></p>")
        if row.get("review_note"):
            html+="<p><b>Review note:</b> "+escape(row["review_note"])+"</p>"
        if row.get("reviewed_utc"):
            html+="<p><b>Reviewed UTC:</b> "+escape(row["reviewed_utc"])+"</p>"
        html+=("<h3>Last source checks</h3><p>New: "+
               escape(row.get("latest_new_utc") or "Not checked")+
               "<br/>Used/CPO: "+
               escape(row.get("latest_used_utc") or "Not checked")+"</p>")
        html+=("<p><small><b>Verify with source</b> records a manual evidence "
               "decision. It does not discover or certify a dealership automatically. "
               "For a new-car franchise, use the manufacturer's official "
               "dealer locator where available.</small></p>")
        self.quality_detail.setHtml(html)

    def selected_quality_row(self):
        return self.current_record(self.quality_table,self.quality_model)

    def reaudit(self):
        try:
            self.inventory_intelligence.migrate_price_only_history()
            result=self.inventory_intelligence.evaluate_dealers()
            self.inventory_intelligence.export_report()
            self.inventory_intelligence.export_vin_overlap_report()
            self.quality_rows=self.inventory_intelligence.quality()
            self.update_quality()
            self.statusBar().showMessage(
                f"Re-audited {result['dealers']} source-backed dealership records",12000)
        except Exception as exc:
            QMessageBox.warning(self,"Quality audit could not complete",str(exc))

    def verify_quality_dealer(self):
        row=self.selected_quality_row()
        if not row:
            return
        url,okay=QInputDialog.getText(
            self,"Document official manufacturer or franchise evidence",
            "Paste the HTTPS manufacturer dealer-locator or official franchise evidence URL:")
        if not okay or not url.strip():
            return
        if not url.strip().startswith("https://"):
            QMessageBox.warning(self,"A source is required",
                "An official HTTPS source URL is required to record this review.")
            return
        self.review_quality_dealer("verified-franchise",url.strip())

    def review_quality_dealer(self,decision,evidence_url=""):
        row=self.selected_quality_row()
        if not row:
            return
        title=("Record manual franchise verification"
               if decision=="verified-franchise" else "Flag non-franchise candidate")
        question=("Confirm that you personally checked a manufacturer or "
                  "authoritative source confirming this new-car franchise? "
                  "This is a manual reviewer decision, not automated verification."
                  if decision=="verified-franchise" else
                  "Flag this record as not a verified new-car franchise? "
                  "The original discovery record and collected evidence are retained.")
        if QMessageBox.question(self,title,question,
                QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes:
            return
        note,okay=QInputDialog.getText(
            self,"Review note","Enter a short evidence/review note (optional):")
        if not okay:
            return
        try:
            self.inventory_intelligence.set_review(
                row["dealer_id"],decision,evidence_url,note)
            self.quality_rows=self.inventory_intelligence.quality()
            self.update_quality()
            self.statusBar().showMessage(
                "Saved manual dealer source review for "+row["name"],15000)
        except Exception as exc:
            QMessageBox.warning(self,"Dealer review failed",str(exc))

    def open_quality_dealer(self,*_):
        row=self.selected_quality_row()
        if not row:
            return
        for n in range(self.scope.count()):
            if self.scope.itemData(n)==row["dealer_id"]:
                self.scope.setCurrentIndex(n)
                self.goto(0)
                return
        QMessageBox.information(self,"Archived dealership",
            "This dealership is excluded from the active directory; its "
            "research and quality review remain available here.")

    def validate_pricing(self):
        try:
            from pricing_validation import validate
            report=validate(ROOT,limit=850)
            self.update_quality()
            self.statusBar().showMessage(
                "Peer asking-price validation: "+
                str(report["median_absolute_pct_error_all"])+
                "% median absolute difference. Not sold-price accuracy.",17000)
        except Exception as exc:
            QMessageBox.warning(self,"Validation unavailable",str(exc))

    def validate_email_patterns(self):
        try:
            from email_pattern_validation import validate
            output=validate(ROOT)
            path=ROOT/"email_pattern_validation.json"
            path.write_text(json.dumps(output,indent=2),encoding="utf-8")
            self.update_quality()
            self.statusBar().showMessage(
                "Published-email pattern holdout: "+
                str(output["top_one_pattern_reproduced_pct"])+
                "% top-choice reproduction. Predicted mailboxes are NOT verified.",17000)
        except Exception as exc:
            QMessageBox.warning(self,"Email-pattern check unavailable",str(exc))

    def decode_vin_batch(self):
        import os
        running=subprocess.run(["pgrep","-f","[v]in_enrichment.py.*--limit"],
            capture_output=True)
        if running.returncode==0:
            QMessageBox.information(self,"VIN decoder active",
                 "A bounded NHTSA vehicle-specification lookup is already running.")
            return
        choice=QMessageBox.question(
            self,"Decode public inventory VINs",
            "Query up to 15 publicly advertised VINs with NHTSA vPIC? "
            "The task is rate-limited and stores manufacturer specification "
            "metadata, not accident history or ownership.",
            QMessageBox.Yes|QMessageBox.No)
        if choice!=QMessageBox.Yes:
            return
        with (ROOT/"vin_enrichment.log").open("a",encoding="utf-8") as out:
            proc=subprocess.Popen(self.worker_command(
                 "vin_enrichment","--folder",str(ROOT),
                 "--limit","15","--pause","2.0"),
                 cwd=HERE,stdout=out,stderr=subprocess.STDOUT,
                 stdin=subprocess.DEVNULL,start_new_session=True)
        self.statusBar().showMessage(
            "NHTSA public VIN specifications lookup started • PID "+
            str(proc.pid),16000)

    def compare_selected(self):
        selected=self.inv_table.selectionModel().selectedRows()
        rows=[]
        seen=set()
        for index in selected:
            source=self.inv_table.model().mapToSource(index)
            if source.row()<0 or source.row()>=len(self.inv_model.rows):
                continue
            item=self.inv_model.rows[source.row()]
            if item.get("id") not in seen:
                rows.append(item)
                seen.add(item.get("id"))
        if len(rows) not in (2,3):
            QMessageBox.information(
                self,"Select vehicles to compare",
                "Choose two or three vehicle rows using Command-click, then "
                "select Compare Vehicles. The comparison uses dealer advertisements.")
            return
        VehicleComparisonDialog(rows,self).exec()

    def save_inventory_view(self):
        name,ok=QInputDialog.getText(
            self,"Save inventory research view",
            "Name this collection of dealer, inventory and freshness filters:")
        if not ok:return
        filters={
            "dealer_id":self.selected_id,
            "search":self.inv_search.text(),
            "type":self.inv_type.currentIndex(),
            "make":self.inv_make.currentText(),
            "max_price":self.inv_max.text(),
            "year_from":self.year_from.text(),
            "year_to":self.year_to.text(),
            "mileage":self.miles_max.text(),
            "rating":self.rating_filter.currentText(),
            "freshness":self.inv_fresh.currentIndex(),
            "sort":self.inv_order.currentIndex()
        }
        try:
            self.workspace_store.save_view(name,filters)
            self.statusBar().showMessage(
                "Saved inventory view '"+name.strip()+"' on this Mac.",12000)
        except ValueError as exc:
            QMessageBox.warning(self,"Cannot save inventory view",str(exc))

    def open_saved_inventory_view(self):
        available=self.workspace_store.views()
        if not available:
            QMessageBox.information(self,"No saved views",
                "Use Save View to preserve your research filters.")
            return
        names=[item["title"] for item in available]
        choice,ok=QInputDialog.getItem(
            self,"Open saved inventory view","Choose a saved research view:",
            names,0,False)
        if not ok:return
        selected=next(x for x in available if x["title"]==choice)
        f=selected["filters"]
        self.select_scope(f.get("dealer_id",""))
        self.inv_search.setText(f.get("search",""))
        self.inv_type.setCurrentIndex(int(f.get("type",0)))
        target=f.get("make","All makes")
        index=self.inv_make.findText(target)
        self.inv_make.setCurrentIndex(max(0,index))
        self.inv_max.setText(f.get("max_price",""))
        self.year_from.setText(f.get("year_from",""))
        self.year_to.setText(f.get("year_to",""))
        self.miles_max.setText(f.get("mileage",""))
        idx=self.rating_filter.findText(f.get("rating","All market signals"))
        self.rating_filter.setCurrentIndex(max(0,idx))
        self.inv_fresh.setCurrentIndex(int(f.get("freshness",0)))
        self.inv_order.setCurrentIndex(int(f.get("sort",0)))
        self.goto(1)
        self.statusBar().showMessage(
            "Loaded saved research view '"+selected["title"]+"'.",12000)

    def open_notes(self,entity_type,entity_id,subject):
        notes=self.workspace_store.notes(entity_type,entity_id,limit=1)
        latest=notes[0] if notes else {}
        dialog=ResearchNoteDialog(subject,latest.get("body",""),self)
        if dialog.exec()!=dialog.Accepted:
            return
        try:
            self.workspace_store.save_note(
                entity_type,entity_id,dialog.editor.toPlainText(),
                latest.get("id"))
            self.statusBar().showMessage(
                "Private research note saved locally.",11000)
        except ValueError as exc:
            QMessageBox.warning(self,"Cannot save research note",str(exc))

    def dealership_notes(self):
        dealer=self.selected_dealer()
        if not dealer:
            QMessageBox.information(self,"Select a dealership",
                "Choose a specific dealership before opening its research notes.")
            return
        self.open_notes("dealer",dealer.id,dealer.name)

    def export_dealership_dossier(self):
        dealer=self.selected_dealer()
        if not dealer:
            QMessageBox.information(self,"Select a dealership",
                "Choose a dealership to export a source-labeled business dossier.")
            return
        try:
            report=report_dossier(
                ROOT,dealer,self.selected_profile(),self.cars,self.people,
                self.inventory_intelligence.quality(dealer.id))
            self.open_file(report)
            self.statusBar().showMessage(
                "Local HTML dealership dossier exported to "+str(report),16000)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Cannot export dossier",str(exc))


    def build_florida(self):
        view=self.page_container()
        bar=QHBoxLayout()
        bar.addWidget(section(
            "Florida Statewide Dealership Coverage",
            "67 counties  ·  official license snapshots  ·  public-source discovery"
        ),1)
        bar.addWidget(self.btn("IMPORT OFFICIAL DEALER CSV",self.import_florida_license_csv,"primary"))
        bar.addWidget(self.btn("DISCOVER FLORIDA DEALERS",self.start_florida_discovery))
        bar.addWidget(self.btn("RETRY INCOMPLETE COUNTIES",self.retry_florida_discovery))
        view.addLayout(bar)
        panel,pl=self.panel()
        self.florida_summary=QTextBrowser()
        self.florida_summary.setFixedHeight(138)
        panel.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        pl.addWidget(self.florida_summary)
        view.addWidget(panel)
        tools=QHBoxLayout()
        self.florida_search=QLineEdit()
        self.florida_search.setPlaceholderText("Search Florida counties…")
        tools.addWidget(self.florida_search,2)
        self.florida_filter=QComboBox()
        self.florida_filter.addItems((
            "All license categories","Franchised dealerships (VF)",
            "Independent used-vehicle dealers (VI)",
            "Other: wholesale, auction, salvage and service"))
        tools.addWidget(self.florida_filter)
        self.florida_source_filter=QComboBox()
        self.florida_source_filter.addItems((
            "All source states","Needs retry","Successfully queried",
            "Not yet checked"))
        self.florida_source_filter.setMinimumWidth(160)
        tools.addWidget(self.florida_source_filter)
        actions=QHBoxLayout()
        actions.addWidget(self.btn("VIEW LICENSE REGISTER",self.open_license_register,"primary"))
        actions.addWidget(self.btn("EXPORT COUNTY AUDIT",self.export_florida_coverage))
        actions.addWidget(self.btn(
            "OPEN FLHSMV DIRECTORY",
            lambda:webbrowser.open("https://www.flhsmv.gov/motor-vehicles-tags-titles/dealers-installers-manufacturers-distributors-importers/mv-rv-mh-dealer-broker-licenses/list-licensed-dealers/")))
        actions.addWidget(self.btn(
            "OPEN STATEWIDE SCAN LOG",
            lambda:self.open_file(ROOT/"florida_statewide_discovery.log")))
        self.florida_search.textChanged.connect(self.update_florida)
        self.florida_filter.currentIndexChanged.connect(self.update_florida)
        self.florida_source_filter.currentIndexChanged.connect(self.update_florida)
        view.addLayout(tools)
        actions.addStretch(1)
        view.addLayout(actions)
        split=QSplitter(Qt.Horizontal)
        area=QWidget()
        wrap=QVBoxLayout(area)
        wrap.setContentsMargins(0,0,0,0)
        columns=[
            ("county","FLORIDA COUNTY",168),
            ("vf_display","VF",68),
            ("vi_display","VI",68),
            ("osm_candidates","DISCOVERED",88),
            ("scan_status","DISCOVERY STATUS",157),
        ]
        self.florida_table,self.florida_model=self.grid(wrap,columns)
        self.florida_table.selectionModel().selectionChanged.connect(self.florida_selected)
        split.addWidget(area)
        detail,dl=self.panel("County Source Evidence")
        detail.setMinimumWidth(300)
        detail.setMaximumWidth(410)
        self.florida_detail=QTextBrowser()
        self.florida_detail.setOpenExternalLinks(True)
        dl.addWidget(self.florida_detail,1)
        dl.addWidget(self.btn("OPEN COUNTY DEALERSHIPS",self.open_county_dealers))
        split.addWidget(detail)
        split.setSizes([950,360])
        view.addWidget(split,1)

    def update_florida(self,*_):
        if not hasattr(self,"florida_model"):
            return
        registry=self.florida_registry.summary()
        progress=self.county_progress.statuses()
        discovered={}
        for d in self.dealers:
            county=d.county if d.county in FLORIDA_COUNTIES else ""
            if county:
                discovered[county]=discovered.get(county,0)+1
        completed=sum(x.get("status") in (
            "completed with candidates","completed empty",
            "candidate records found") for x in progress.values())
        failed=sum(x.get("status") in (
            "source unavailable","rate limited","source error",
            "no data or source unavailable") for x in progress.values())
        unchecked=max(0,67-len(progress))
        summary=(
            "<h3>Florida public-source dealership intelligence</h3>"
            "<p><b>67 counties in scope</b> · "
            "<b>"+str(completed)+"</b> counties with a successful OSM query · "
            "<b>"+str(failed)+"</b> needing source retry · "
            "<b>"+str(unchecked)+"</b> not yet attempted.</p>"
            "<p><b>"+str(len(self.dealers))+"</b> indexed non-excluded dealership "
            "candidates. Source results are not dealer-license verification.</p>"
            "<p><b>License snapshots:</b> "+
            str(registry["counties_with_license_data"])+
            " of 67 counties with imported records · "+
            str(registry["franchise_licenses"])+" VF · "+
            str(registry["independent_licenses"])+" VI · "+
            str(registry["other_license_classes"])+" other licenses.</p>"
            "<p><small>Empty results mean no named OSM candidates returned, not "
            "zero real dealerships. Unavailable sources are tracked separately; "
            "license data must be verified against its dated original source.</small></p>"
        )
        self.florida_summary.setHtml(summary)
        query=self.florida_search.text().casefold().strip()
        group=self.florida_filter.currentIndex()
        source_filter=self.florida_source_filter.currentIndex()
        success_states={"completed with candidates","completed empty",
                        "candidate records found"}
        records=[]
        for item in self.florida_registry.county_coverage():
            county=item["county"]
            if query and query not in county.casefold():
                continue
            scan=progress.get(county,{})
            row=dict(item)
            row["osm_candidates"]=discovered.get(county,0)
            row["vf_display"]=row["franchise"] if row["total"] else "—"
            row["vi_display"]=row["independent"] if row["total"] else "—"
            status=scan.get("status","Not checked")
            row["scan_status"]=(
                "Legacy result; retry source"
                if status=="no data or source unavailable" else status)
            successful=scan.get("status") in success_states
            if source_filter==1 and (successful or not scan):continue
            if source_filter==2 and not successful:continue
            if source_filter==3 and scan:continue
            if group==1 and not row["franchise"]:continue
            if group==2 and not row["independent"]:continue
            if group==3 and not row["other"]:continue
            records.append(row)
        self.fill_table(self.florida_table,self.florida_model,records)
        self.florida_table.sortByColumn(0,Qt.AscendingOrder)
        if records:self.florida_table.selectRow(0)
        self.florida_selected()

    def florida_selected(self,*_):
        record=self.current_record(self.florida_table,self.florida_model)
        if record is None:
            self.florida_detail.setHtml(
                "<h3>County source review</h3><p>Select a county for "
                "license data and discovery details.</p>")
            return
        county=record["county"]
        progress=self.county_progress.statuses().get(county,{})
        license_count=record["franchise"]+record["independent"]
        source_rows=self.florida_registry.entries(county=county,limit=500)
        official=(self.florida_registry.summary()["imports"]>0 and bool(source_rows))
        detail=(
            "<h2>"+escape(county)+" County</h2>"
            "<p><b>License data:</b> "+
            ("Source snapshot imported for this county"
             if official else "Not yet imported or no records in source")+"</p>"
            "<p>Franchised (VF): <b>"+
            (str(record["franchise"]) if record["total"] else "Not established")+
            "</b><br/>Independent (VI): <b>"+
            (str(record["independent"]) if record["total"] else "Not established")+
            "</b><br/>Other license classes: <b>"+
            (str(record["other"]) if record["total"] else "Not established")+
            "</b></p>"
            "<p>Web-discovered dealership candidates with county attribution: <b>"+
            str(record["osm_candidates"])+"</b></p>"
            "<h3>OpenStreetMap county discovery</h3>"
            "<p>Status: "+escape(progress.get("status") or "Not checked")+
            "<br/>Last attempted: "+
            escape(progress.get("last_attempt_utc") or "Not checked")+
            "<br/>Last successful: "+
            escape(progress.get("last_success_utc") or "Not checked")+
            "<br/>Most recent source: "+
            escape(progress.get("source_endpoint") or "Not recorded")+
            "<br/>HTTP status: "+
            escape(progress.get("http_status") or "Not recorded")+
            "<br/>Source detail: "+
            escape(progress.get("message") or "No source details")+"</p>"
        )
        if source_rows:
            detail+="<h3>License source preview</h3>"
            for x in source_rows[:10]:
                detail+=("<p><b>"+escape(x["name"])+"</b> · "+
                         escape(x["license_type"])+" · "+
                         escape(x["license_status"])+"<br/>"+
                         escape(x["city"])+"</p>")
            if len(source_rows)>10:
                detail+="<p>Further records are in the imported license database.</p>"
            url=source_rows[0]["source_url"]
            if url.startswith(("https://","http://")):
                detail+="<p><a href='"+escape(url)+"'>Open original licensing source</a></p>"
        detail+=(
            "<hr/><p><small>Web discovery does not prove a dealer license "
            "or current operation. License records should be checked for "
            "validity, location and date before making licensing claims.</small></p>")
        self.florida_detail.setHtml(detail)

    def export_florida_coverage(self):
        counts={}
        for dealer in self.dealers:
            if dealer.county in FLORIDA_COUNTIES:
                counts[dealer.county]=counts.get(dealer.county,0)+1
        try:
            path=self.florida_registry.export_coverage_audit(
                self.county_progress.statuses(),counts)
            self.statusBar().showMessage(
                "67-county source audit exported to "+str(path),16000)
            self.open_file(path)
        except OSError as error:
            QMessageBox.warning(self,"County report export failed",str(error))

    def open_license_register(self):
        LicenseRegistryDialog(self.florida_registry,self).exec()

    def import_florida_license_csv(self):
        filepath,_=QFileDialog.getOpenFileName(
            self,"Import licensed Florida dealership records",
            str(ROOT),"CSV Files (*.csv)")
        if not filepath:return
        default=("https://www.flhsmv.gov/motor-vehicles-tags-titles/"
                 "dealers-installers-manufacturers-distributors-importers/"
                 "mv-rv-mh-dealer-broker-licenses/list-licensed-dealers/")
        url,ok=QInputDialog.getText(
            self,"License data provenance",
            "Official source URL for this downloaded CSV:",
            text=default)
        if not ok:return
        sourcedate,ok=QInputDialog.getText(
            self,"License snapshot date",
            "Publication/snapshot date (YYYY-MM-DD; leave blank if unknown):")
        if not ok:return
        try:
            result=self.florida_registry.import_csv(filepath,url,sourcedate)
            self.update_florida()
            QMessageBox.information(self,"Florida license source imported",
                str(result["accepted_or_updated"])+
                " source-attributed records added or updated. "+
                str(result["retail"])+
                " records have retail dealer license classes. "
                "Import does not establish that all 67 counties are covered.")
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Florida license import failed",str(exc))

    def open_county_dealers(self):
        selected=self.current_record(self.florida_table,self.florida_model)
        if not selected:return
        self.county_filter.setCurrentText(selected["county"])
        self.goto(2)

    def retry_florida_discovery(self):
        self.start_florida_discovery(failed_only=True)

    def start_florida_discovery(self,failed_only=False):
        process=subprocess.run(
            ["pgrep","-f","(florida_discovery.py|--worker florida_discovery).*--folder"],
            capture_output=True,text=True)
        if self.demo_mode:
            QMessageBox.information(self,"Synthetic demo","Live source discovery is disabled.")
            return
        if process.returncode==0:
            QMessageBox.information(self,"Statewide discovery already active",
                "A Florida county discovery pass is running. "
                "See the statewide log for source access and progress.")
            return
        answer=QMessageBox.question(
            self,"Retry incomplete county sources" if failed_only
            else "Run statewide dealer discovery",
            ("Retry counties without a successful public OSM source response? "
             if failed_only else
             "Search Florida's 67 counties using public OSM dealer records? ")+
            "The system respects rate limits, pauses requests and records "
            "source failures separately from valid empty results. It cannot "
            "verify the status of a motor-vehicle dealer license.",
            QMessageBox.Yes|QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        python=HERE/".venv"/"bin"/"python"
        logfile=ROOT/"florida_statewide_discovery.log"
        command=self.worker_command(
            "florida_discovery","--folder",str(ROOT),
            "--max-counties","67","--delay","12","--recheck-days","14"
        )
        if failed_only:
            command.append("--failed-only")
        with logfile.open("a",encoding="utf-8") as output:
            process=subprocess.Popen(
                command,cwd=HERE,stdout=output,stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,start_new_session=True)
        self.statusBar().showMessage(
            "Florida county discovery started • PID "+str(process.pid),18000)

    def goto(self,index):
        self.page=index;self.stack.setCurrentIndex(index)
        for i,b in enumerate(self.nav_buttons):b.setChecked(i==index)
        names=("Overview","Vehicle inventory","Dealerships",
               "People & leadership","Market signals","Live feed & updates",
               "Data quality & sources","Florida statewide coverage",
               "Research center")
        descriptions=(
            "A connected view of dealer businesses, inventory and staff.",
            "Public new, used and certified vehicle advertisements from dealerships.",
            "Search known dealerships and verify each store's business information.",
            "Published professional contacts, roles and source links.",
            "Peer asking-price comparisons with clear confidence levels.",
            "Daily morning, afternoon and evening checks plus manual refresh.",
            "VIN histories, dealer verification, pricing validation and source audits.",
            "Florida county research, license-source import and statewide discovery progress.",
            "Competitor watchlists, licensing review and professional source-backed reports."
        )
        self.title.setText(names[index]);self.subtitle.setText(descriptions[index])
        self.refresh_page()

    def selected_dealer(self):
        return next((d for d in self.dealers if d.id==self.selected_id),None)

    def selected_profile(self):
        return next((r for r in self.profiles if r["dealer_id"]==self.selected_id),{})

    def scope_changed(self):
        self.selected_id=str(self.scope.currentData() or "")
        self.refresh_page()

    def reload(self):
        try:
            saved=self.selected_id
            self.dealers=[d for d in self.repo.dealers() if not d.exclude]
            active={d.id for d in self.dealers}
            self.evidence=self.contact_store.rows()
            self.people=[p for p in self.contact_store.enriched_staff(
                self.repo.employees(),suppression=self.repo.suppressed())
                if p.dealer_id in active]
            self.used_cars=[c for c in self.inventory.listings(50000)
                            if c.get("dealer_id") in active]
            self.new_cars=[c for c in self.new_inventory.listings(50000)
                           if c.get("dealer_id") in active]
            self.cars=self.new_cars+self.used_cars
            self.price_reduced_ids=self.recent_price_reductions()
            self.profiles=self.intel.profiles();self.groups=self.intel.groups()
            self.executives=self.intel.executives()
            self.coverage=self.inventory.scan_status()
            self.new_coverage=self.new_inventory.scan_status()
            self.quality_rows=self.inventory_intelligence.quality()
            signature=(len(self.people),sum(bool(p.email) for p in self.people))
            if signature!=self._inference_signature:
                self.email_inference.rebuild()
                self._inference_signature=signature
            self.inferred=[x for x in self.email_inference.candidates()
                           if x.get("dealer_id") in active]
            self.scope.blockSignals(True)
            self.scope.clear();self.scope.addItem("All Florida dealership candidates","")
            for d in sorted(self.dealers,key=lambda x:(x.name.casefold(),x.city.casefold())):
                self.scope.addItem(d.name+" / "+(d.city or "City unknown"),d.id)
            for n in range(self.scope.count()):
                if self.scope.itemData(n)==saved:
                    self.scope.setCurrentIndex(n);break
            self.scope.blockSignals(False)
            self.selected_id=str(self.scope.currentData() or "")
            values=(len(self.dealers),len(self.new_cars),len(self.used_cars),
                    len(self.people),
                    sum(c.get("price") is not None for c in self.cars),
                    sum(bool(p.email) for p in self.people))
            for l,v in zip(self.metrics,values):l.setText(format(v,","))
            run=self.inventory.run_status()
            self.badge.setText("SYNTHETIC DEMO" if self.demo_mode else
                           "FEED ACTIVE" if run.get("state")=="running" else "LOCAL DATABASE")
            self.refresh_page()
        except Exception as exc:
            self.statusBar().showMessage("Data refresh: "+str(exc),12000)

    def refresh_page(self):
        if not hasattr(self,"page"):return
        callbacks=(self.update_overview,self.update_inventory,self.update_dealers,
                   self.update_people,self.update_market,self.update_feed,
                   self.update_quality,self.update_florida,
                   self.research_center.refresh)
        callbacks[self.page]()

    def in_scope(self,r):
        return not self.selected_id or text(r,"dealer_id")==self.selected_id

    def update_overview(self):
        dealer=self.selected_dealer()
        if not dealer:
            self.overview_name.setText("Florida Dealership Research Network")
            self.overview_desc.setText(
                "Florida statewide, 67 counties  ·  Dealership records, inventory and contact intelligence")
            websites=sum(bool(d.website) for d in self.dealers)
            audited=len(self.quality_rows)
            flagged=sum(1 for item in self.quality_rows
                        if item.get("duplicate_count",0)>0)
            excluded=max(0,len(self.repo.dealers())-len(self.dealers))
            quality=self.inventory_intelligence.summary()
            new_checked=len(self.new_coverage)
            used_checked=len(self.coverage)
            new_with_ads=sum(x.get("listings",0)>0 for x in self.new_coverage)
            used_with_ads=sum(x.get("listings_found",0)>0 for x in self.coverage)
            left=(
                "<h3 style='color:#162F44'>Dealership Research Directory</h3>"
                "<p>One searchable statewide workspace for dealership identities, "
                "business contacts and original source evidence.</p>"
                "<table width='100%' cellspacing='0' cellpadding='10'>"
                "<tr bgcolor='#F3F6F8'><td>Active dealership candidates</td>"
                "<td align='right'><b>"+format(len(self.dealers),",")+"</b></td></tr>"
                "<tr><td>Candidate records with a website</td>"
                "<td align='right'><b>"+format(websites,",")+"</b></td></tr>"
                "<tr bgcolor='#F3F6F8'><td>Dealer records audited</td>"
                "<td align='right'><b>"+format(audited,",")+"</b></td></tr>"
                "<tr><td>Excluded records retained for audit</td>"
                "<td align='right'><b>"+format(excluded,",")+"</b></td></tr>"
                "<tr bgcolor='#F3F6F8'><td>Possible duplicate dealer records</td>"
                "<td align='right'><b>"+str(flagged)+"</b></td></tr>"
                "</table><h3 style='color:#162F44'>Start Researching</h3>"
                "<p><b>Search across the network:</b> use the search command "
                "in the header or press Command–K to find dealerships, "
                "VINs, stock numbers, people and dealer groups.</p>"
                "<p><b>Focus on a business:</b> choose a dealership in the header "
                "to see its published phones, ownership evidence, employees, "
                "new inventory, used inventory, CPO vehicles and sources.</p>"
                "<p style='color:#66798A'><small>These are discovery records. "
                "Franchise status is not assumed unless documented by "
                "authoritative evidence.</small></p>"
            )
            self.overview_profile.setHtml(left)
            used=sum(x.get("condition")=="used" for x in self.used_cars)
            cpo=sum(x.get("condition")=="certified" for x in self.used_cars)
            right=(
                "<h3 style='color:#162F44'>Public Inventory Snapshot</h3>"
                "<p>Observed dealership advertisements, not completed sales.</p>"
                "<table width='100%' cellspacing='0' cellpadding='10'>"
                "<tr bgcolor='#F3F6F8'><td>New vehicles</td>"
                "<td align='right'><b>"+format(len(self.new_cars),",")+"</b></td></tr>"
                "<tr><td>Used vehicles</td>"
                "<td align='right'><b>"+format(used,",")+"</b></td></tr>"
                "<tr bgcolor='#F3F6F8'><td>Dealer-advertised CPO vehicles</td>"
                "<td align='right'><b>"+format(cpo,",")+"</b></td></tr>"
                "<tr><td>Listings with a VIN</td>"
                "<td align='right'><b>"+str(quality["vin_coverage_pct"])+"%</b></td></tr>"
                "<tr bgcolor='#F3F6F8'><td>Observed in the past 48 hours</td>"
                "<td align='right'><b>"+str(quality["fresh_pct"])+"%</b></td></tr>"
                "</table><h3 style='color:#162F44'>Source Coverage</h3>"
                "<p><b>New-vehicle feeds:</b> "+str(new_with_ads)+" with indexed "
                "ads from "+str(new_checked)+" checked businesses.</p>"
                "<p><b>Used/CPO feeds:</b> "+str(used_with_ads)+" with indexed "
                "ads from "+str(used_checked)+" checked businesses.</p>"
                "<h3 style='color:#162F44'>Workforce Research</h3>"
                "<p><b>"+format(len(self.people),",")+"</b> indexed employee "
                "records; <b>"+format(sum(bool(p.email) for p in self.people),",")+
                "</b> with a published professional work email.</p>"
                "<p style='color:#66798A'><small>Coverage is incomplete on some "
                "websites. Missing indexed inventory does not mean the "
                "dealership has zero vehicles available.</small></p>"
            )
            self.overview_summary.setHtml(right)
            return
        self.overview_name.setText(dealer.name)
        self.overview_desc.setText((dealer.city or "City unknown")+"   /   "+
                                  (dealer.brand or "Brand unverified"))
        profile=self.selected_profile()
        dealer_quality=self.inventory_intelligence.quality(dealer.id) or {}
        fields=[
            ("Identity verification",dealer_quality.get("status") or "Pending audit"),
            ("Record completeness",(
                str(dealer_quality.get("completeness_score",0))+
                "/100 fields; not a verification probability")),
            ("Address",profile.get("address") or dealer.address),
            ("Location",(profile.get("city") or dealer.city)+" / "+(profile.get("postal_code") or "")),
            ("Main phone",profile.get("phone")),("Sales phone",profile.get("sales_phone")),
            ("Service phone",profile.get("service_phone")),("Parts phone",profile.get("parts_phone")),
            ("Finance phone",profile.get("finance_phone")),
            ("Business email",profile.get("business_email")),
            ("Business hours",profile.get("opening_hours")),
            ("Dealer group",profile.get("group_name")),
            ("Ownership evidence",profile.get("group_status")),
            ("Named owner",profile.get("owner_name")),
            ("Published owner work email",profile.get("owner_email")),
            ("Internal dealership ID",dealer.id),
            ("Website",dealer.website),
        ]
        html="<table cellspacing='0' cellpadding='8' width='100%'>"
        for i,(label,value) in enumerate(fields):
            value=escape(value if value else "Not publicly established")
            html+=("<tr style='background:"+("#F2F6F8" if i%2 else "#FFFFFF")+"'>"
                   "<td width='36%' style='color:#738393'>"+escape(label)+"</td>"
                   "<td><b>"+value+"</b></td></tr>")
        self.overview_profile.setHtml(html+"</table>")
        people=[p for p in self.people if p.dealer_id==dealer.id]
        cars=[c for c in self.cars if c["dealer_id"]==dealer.id]
        group=profile.get("group_name") or ""
        leaders=[e for e in self.executives if group and e["group_name"]==group]
        stock=summaries(self.cars,dealer.id)
        price_moves=published_price_moves(ROOT,dealer.id)
        inferred_count=sum(1 for x in self.inferred if x["dealer_id"]==dealer.id)
        html="<h3>Published inventory / sales-side intelligence</h3>"
        html+=("<table cellspacing='0' cellpadding='8' width='100%'>"
               "<tr style='background:#EBF1F5'><th align='left'>TYPE</th>"
               "<th align='right'>INDEXED</th>"
               "<th align='right'>FRESH</th>"
               "<th align='right'>MEDIAN ASKING</th></tr>")
        for label,key in (("NEW","new"),("USED","used"),("DEALER-LABELED CPO","certified")):
            s=stock[key]
            html+=("<tr><td>"+label+"</td><td align='right'>"+
                   str(s["indexed"])+"</td><td align='right'>"+
                   str(s["reconfirmed"])+"</td><td align='right'>"+
                   money(s["median_asking"])+"</td></tr>")
        html+="</table>"
        html+="<h3>Advertisement value (NOT revenue)</h3>"
        for kind,label in (("new","New"),("used","Used"),("certified","CPO")):
            s=stock[kind]
            change=price_moves.get(kind,{})
            html+=("<p><b>"+label+"</b> — current published asking totals: "+
                   money(s["sum_asking"])+" across "+str(s["price_count"])+
                   " recently reconfirmed priced listings.<br/>"
                   "Newly indexed in 7 days: "+str(s["indexed_last_7"])+
                   " | Observed price reductions: "+str(change.get("drops_observed",0))+
                   " | Median days since first observed: "+
                   (str(s["median_days_observed"]) if s["median_days_observed"] is not None else "—")+"</p>")
        names=[
            ("Staff records",len(people)),
            ("Published staff work emails",sum(bool(p.email) for p in people)),
            ("Predicted emails (unverified)",inferred_count),
            ("Associated group leadership profiles",len(leaders)),
        ]
        html+="<h3>Workforce and leadership</h3><table width='100%' cellpadding='8'>"
        for label,total in names:
            html+="<tr><td>"+escape(label)+"</td><td align='right'><b>"+str(total)+"</b></td></tr>"
        html+="</table>"
        used_scan=next((x for x in self.coverage if x.get("dealer_id")==dealer.id),{})
        new_scan=next((x for x in self.new_coverage if x.get("dealer_id")==dealer.id),{})
        html+=("<h3>Source freshness</h3><p>New: "+
               escape(new_scan.get("state") or "Not yet scanned")+
               " / "+escape(new_scan.get("last_check_utc") or "—")+
               "<br/>Used/CPO: "+escape(used_scan.get("status") or "Not yet scanned")+
               " / "+escape(used_scan.get("last_check_utc") or "—")+"</p>")
        transactions=self.authorized_sales.metrics(dealer.id)
        html+="<h3>Completed transactions (authorized records only)</h3>"
        if transactions:
            html+=("<table cellspacing='0' cellpadding='8' width='100%'>"
                   "<tr style='background:#EAF0F4'><th align='left'>TYPE</th>"
                   "<th align='right'>SOLD UNITS</th>"
                   "<th align='right'>SALES REVENUE</th>"
                   "<th align='right'>AVG SOLD</th></tr>")
            for label,kind in (("NEW","new"),("USED","used"),("CPO","certified")):
                x=transactions.get(kind)
                html+=("<tr><td>"+label+"</td><td align='right'>"+
                    (str(x["sold_units"]) if x else "—")+"</td><td align='right'>"+
                    (money(x["sales_revenue"]) if x else "—")+"</td><td align='right'>"+
                    (money(x["average_sale_price"]) if x else "—")+"</td></tr>")
            html+="</table>"
            html+="<p><b>Authorized imported records, not public estimates.</b> "
            html+="Imported date ranges and fields vary. "
            for kind,x in transactions.items():
                html+=(escape(kind.upper())+" "+escape(x["from_date"])+
                       " through "+escape(x["to_date"])+". ")
            html+="</p><p><b>Reported dealership gross profit fields:</b><br/>"
            for kind,label in (("new","New"),("used","Used"),("certified","CPO")):
                x=transactions.get(kind)
                if not x:continue
                front=money(x.get("front_gross")) if x.get("front_gross") is not None else "Not supplied"
                back=money(x.get("back_gross")) if x.get("back_gross") is not None else "Not supplied"
                html+=escape(label)+": front "+front+", back "+back+"<br/>"
            html+="</p>"
        else:
            html+=("<p>No dealer-authorized sold-vehicle transactions have "
                   "been imported for this dealership. Sold units, revenue, "
                   "gross profit and close rates are UNKNOWN, not zero.</p>")
        html+=("<hr/><p>Publicly advertised inventory is not proof of a sale. "
               "Source timestamps and listing status matter. "
               "An authorized dealer transaction CSV can add actual new, used, "
               "and CPO sold units and sold prices; customer contact fields "
               "are not imported. The asking-price totals above are NOT "
               "sales revenue.</p>")
        self.overview_summary.setHtml(html)

    def import_sales_csv(self):
        source,_=QFileDialog.getOpenFileName(
            self,"Import dealer-authorized vehicle sales data",
            str(ROOT),"CSV Files (*.csv)")
        if not source:return
        answer=QMessageBox.question(
            self,"Confirm authorized dealership transaction data",
            "Only import dealership sales data you are authorized to use. "
            "The importer ignores customer names, addresses, phone numbers "
            "and other customer details. Continue?",
            QMessageBox.Yes|QMessageBox.No)
        if answer!=QMessageBox.Yes:
            return
        try:
            result=self.authorized_sales.import_csv(source)
            self.reload()
            QMessageBox.information(
                self,"Sale records imported",
                f"{result['imported_or_updated']:,} records imported/updated; "
                f"{result['rejected']:,} invalid rows skipped. "
                "Only authorized vehicle/transaction fields are retained.")
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"Sales CSV import failed",str(exc))

    def current_record(self,table,model):
        idx=table.currentIndex()
        if not idx.isValid():return None
        src=table.model().mapToSource(idx)
        if src.row()<0 or src.row()>=len(model.rows):return None
        return model.rows[src.row()]

    def fill_table(self,table,model,records,autoselect=True):
        """Keep a vehicle/person selected as database refreshes arrive."""
        previous=self.current_record(table,model)
        old_key=(text(previous,"id") or
                 (text(previous,"name")+"|"+text(previous,"dealership"))
                 if previous else "")
        model.load(records)
        if not records:return
        chosen=None
        if old_key:
            for i,row in enumerate(records):
                identity=(text(row,"id") or
                          (text(row,"name")+"|"+text(row,"dealership")))
                if identity==old_key:
                    chosen=i
                    break
        if chosen is not None:
            proxy_index=table.model().mapFromSource(model.index(chosen,0))
            if proxy_index.isValid():
                table.selectRow(proxy_index.row())
                return
        if autoselect:
            table.selectRow(0)

    def update_inventory(self,*_):
        if not hasattr(self,"inv_search"):return
        q=self.inv_search.text().casefold().strip()
        freshness=self.inv_fresh.currentIndex() if hasattr(self,"inv_fresh") else 0
        boundary24=datetime.now(timezone.utc)-timedelta(hours=24)
        boundary48=datetime.now(timezone.utc)-timedelta(hours=48)
        reduced=getattr(self,"price_reduced_ids",set())
        condition=self.inv_type.currentIndex()
        choice=self.inv_make.currentText()
        maxraw=self.inv_max.text().replace(",","").replace(chr(36),"").strip()
        try:ceiling=int(maxraw) if maxraw else None
        except ValueError:ceiling=None
        makes=sorted(set(c.get("make","") for c in self.cars if c.get("make")))
        if makes!=[self.inv_make.itemText(i) for i in range(1,self.inv_make.count())]:
            self.inv_make.blockSignals(True);self.inv_make.clear()
            self.inv_make.addItem("All makes");self.inv_make.addItems(makes)
            idx=self.inv_make.findText(choice)
            self.inv_make.setCurrentIndex(idx if idx>=0 else 0)
            self.inv_make.blockSignals(False)
        def to_int(entry):
            value=entry.text().replace(",","").strip()
            try:return int(value) if value else None
            except ValueError:return None
        fromyear=to_int(self.year_from);toyear=to_int(self.year_to)
        maxmiles=to_int(self.miles_max)
        rating=self.rating_filter.currentText()
        items=[]
        for c in self.cars:
            if not self.in_scope(c):continue
            if condition==1 and c.get("condition")!="new":continue
            if condition==2 and c.get("condition")!="used":continue
            if condition==3 and c.get("condition")!="certified":continue
            seen=None
            try:
                seen=datetime.fromisoformat(c.get("last_seen_utc") or "")
                if seen.tzinfo is None:seen=seen.replace(tzinfo=timezone.utc)
            except (ValueError,TypeError):pass
            if freshness==1 and (seen is None or seen<boundary24):continue
            if freshness==2 and (seen is None or seen<boundary48):continue
            if freshness==3 and c.get("id") not in reduced:continue
            if freshness==4 and c.get("status")!="price needs verification":continue
            if freshness==5 and (seen is not None and seen>=boundary48):continue
            if self.inv_make.currentIndex()>0 and c.get("make")!=self.inv_make.currentText():continue
            if ceiling is not None and (c.get("price") is None or c["price"]>ceiling):continue
            if fromyear is not None and (c.get("year") is None or c["year"]<fromyear):continue
            if toyear is not None and (c.get("year") is None or c["year"]>toyear):continue
            if maxmiles is not None and (c.get("mileage") is None or c["mileage"]>maxmiles):continue
            if rating!="All market signals" and c.get("deal_rating")!=rating:continue
            blob=" ".join(text(c,k) for k in
                          ("year","make","model","trim","vin","stock","dealership","city")).casefold()
            if q and q not in blob:continue
            items.append(c)
        self.fill_table(self.inv_table,self.inv_model,items)
        self.inv_count.setText(
            f"{len(items):,} indexed vehicle advertisements  ·  "
            "Click a column heading to sort; right-click for source and VIN actions.")
        self.apply_inventory_sort()
        self.vehicle_selected()

    def vehicle_html(self,c):
        if not c:return "<h3>Vehicle detail</h3><p>Select an advertisement to inspect price, condition and sources.</p>"
        title=escape(c.get("year"))+" "+escape(c.get("make"))+" "+escape(c.get("model"))
        info=f"<h2>{title}</h2><p><b>{escape(c.get('dealership'))}</b><br/>{escape(c.get('trim'))}</p>"
        if c.get("status")=="price needs verification":
            info+=(
                "<h2 style='color:#A25E25'>Asking price needs verification</h2>"
                "<p>The source currently shows "+money(c.get("price"))+
                ", which may be a payment, deposit or incorrect extraction. "
                "Do not treat this amount as the vehicle's full asking price.</p>")
        else:
            info+=f"<h2>{money(c.get('price'))}</h2><p>Published dealer asking price</p>"
        if c.get("condition")=="new" and c.get("msrp"):
            msrp=c["msrp"]
            info+="<p><b>Published MSRP:</b> "+money(msrp)
            if c.get("price") is not None:
                if c["price"] <= msrp:
                    info+=("<br/><b>Asking below MSRP:</b> "+
                           money(msrp-c["price"]))
                else:
                    info+=("<br/><b>Asking above MSRP:</b> "+
                           money(c["price"]-msrp))
            info+="</p>"
        info+="<hr/>"
        info+=("<p><b>Peer signal:</b> "+escape(c.get("deal_rating") or "Not rated")+
               "<br/><b>Peer asking estimate:</b> "+money(c.get("market_estimate"))+
               "<br/><b>Gap:</b> "+percent(c.get("gap_pct"))+
               "<br/><b>Confidence:</b> "+escape(c.get("confidence") or "No comparable group")+
               "<br/><b>Comps:</b> "+str(c.get("comp_count") or 0)+" across "+
               str(c.get("comp_dealers") or 0)+" other dealerships</p>")
        info+="<p>"+escape(c.get("market_reason"))+"</p>"
        trend=self.market.trend_for(c.get("make",""),c.get("model",""))
        info+=("<p><b>7-day asking-price trend:</b> "+
               (percent(trend) if trend is not None else
                "Collecting history; needs multiple daily snapshots")+"</p><hr/>")
        info+=("<p><b>Condition:</b> "+escape(c.get("condition"))+
               "<br/><b>Mileage:</b> "+escape(c.get("mileage") or "Not reported")+
               "<br/><b>VIN:</b> "+escape(c.get("vin") or "Not published")+
               "<br/><b>Stock:</b> "+escape(c.get("stock") or "Not published")+
               "<br/><b>Observed UTC:</b> "+escape(c.get("last_seen_utc"))+"</p>")
        link=c.get("listing_url") or ""
        if link.startswith(("http://","https://")):
            info+='<p><a href="'+escape(link)+'">OPEN DEALER VEHICLE LISTING</a></p>'
        if c.get("id"):
            feed="new" if c.get("condition")=="new" else "preowned"
            timeline=self.inventory_intelligence.lifecycle(feed,c["id"])
            info+="<hr/><h3>VIN-level listing history</h3>"
            info+=("<p><b>Saved observations:</b> "+
                   str(timeline.get("observation_count",0))+
                   "<br/><b>Earliest recorded:</b> "+
                   escape(timeline.get("first_observed") or "Not available")+
                   "<br/><b>Last recorded:</b> "+
                   escape(timeline.get("last_observed") or "Not available")+
                   "<br/><b>Observed asking-price decreases:</b> "+
                   str(timeline.get("price_reductions",0))+
                   "<br/><b>Same VIN seen at other dealers:</b> "+
                   str(len(timeline.get("other_dealer_appearances",[])))+"</p>")
            price_steps=timeline.get("distinct_price_steps",[])
            if price_steps:
                info+="<p><b>Observed asking-price steps:</b><br/>"
                for step in price_steps[-5:]:
                    info+=(escape(step.get("observed_utc"))+" — "+
                           money(step.get("price"))+"<br/>")
                info+="</p>"
            info+=("<small>Historic price-only records do not prove stock "
                   "availability. A VIN appearing at another seller does "
                   "not establish a completed transfer or sale.</small>")
        decoded=self.vin_decoder.cached(c.get("vin","")) if c.get("vin") else None
        if decoded:
            info+="<hr/><h3>NHTSA manufacturer specification lookup</h3>"
            info+=("<p><b>Decode status:</b> "+
                   escape(decoded.get("result_status"))+
                   "<br/><b>Make/model:</b> "+
                   escape(decoded.get("vehicle_make"))+" / "+
                   escape(decoded.get("vehicle_model"))+
                   "<br/><b>Model year:</b> "+
                   escape(decoded.get("model_year"))+
                   "<br/><b>Body:</b> "+
                   escape(decoded.get("body_class"))+
                   "<br/><b>Powertrain:</b> "+
                   escape(decoded.get("fuel_type"))+
                   "<br/><b>Drive:</b> "+
                   escape(decoded.get("drive_type"))+"</p>")
            if decoded.get("result_status")=="decoded" and str(
                  decoded.get("model_year","")).isdigit() and c.get("year") and abs(
                  int(decoded["model_year"])-c["year"])>=2:
                info+=("<p style='color:#AB2930'><b>VIN/model year mismatch "
                       "— source review required.</b></p>")
            info+="<small>NHTSA vPIC is not a title, accident, mileage or inspection report.</small>"
        history=self.market.price_history(c["id"],limit=8) if c.get("id") else []
        if len(history)>=2:
            first=history[-1].get("asking_price")
            last=history[0].get("asking_price")
            if first and last and first!=last:
                info+=("<p><b>Observed asking-price movement:</b> "+
                       money(first)+" → "+money(last)+" (published listings)</p>")
        examples=self.market.comparable_examples(c["id"]) if c.get("id") else []
        if examples:
            info+="<hr/><h3>Comparable dealer asking prices</h3>"
            for x in examples[:5]:
                comp=(escape(x.get("year"))+" "+escape(x.get("make"))+" "+
                      escape(x.get("model"))+" — "+money(x.get("price"))+"<br/>"+
                      escape(x.get("dealership")))
                link=x.get("url") or ""
                if link.startswith(("http://","https://")):
                    comp='<a href="'+escape(link)+'">'+comp+"</a>"
                info+="<p>"+comp+"</p>"
        info+="<hr/><small>Estimate compares dealer advertisements, not transaction prices. Condition, accident history, options, title and fees may differ.</small>"
        return info

    def export_inventory(self):
        records=self.inv_model.rows
        if not records:
            QMessageBox.information(self,"No matching inventory","There are no rows to export.")
            return
        path,_=QFileDialog.getSaveFileName(self,"Export matching vehicle inventory",
                     str(ROOT/"dealer_atlas_inventory_search.csv"),"CSV Files (*.csv)")
        if not path:return
        fields=list(records[0].keys())
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as stream:
                writer=csv.DictWriter(stream,fieldnames=fields)
                writer.writeheader();writer.writerows(records)
            self.statusBar().showMessage(f"Exported {len(records)} vehicle records to {path}",15000)
        except OSError as exc:
            QMessageBox.warning(self,"Export failed",str(exc))

    def vehicle_selected(self,*_):
        self.inv_detail.setHtml(self.vehicle_html(self.current_record(self.inv_table,self.inv_model)))

    def update_dealers(self,*_):
        q=self.dealer_search.text().casefold().strip()
        county=self.county_filter.currentText() if hasattr(self,"county_filter") else "All Florida counties"
        self.fill_table(self.dealer_table,self.dealer_model,
                        [d for d in self.dealers
                         if (not q or q in (d.name+" "+d.city+" "+d.brand+" "+d.county).casefold())
                         and (county=="All Florida counties" or
                              (county=="County not established" and not d.county) or
                              d.county==county)],
                        autoselect=False)

    def open_dealer(self,*_):
        row=self.current_record(self.dealer_table,self.dealer_model)
        if row:
            for i in range(self.scope.count()):
                if self.scope.itemData(i)==row.id:
                    self.scope.setCurrentIndex(i);break
            self.goto(0)

    def update_people(self,*_):
        q=self.people_search.text().casefold().strip()
        mode=self.people_kind.currentIndex()
        rows=[]
        if mode in (0,1,3):
            rows.extend(p for p in self.people if self.in_scope(p)
                        and (mode!=3 or bool(p.email)))
        if mode in (0,2):
            group=(self.selected_profile().get("group_name","") if self.selected_id else "")
            for e in self.executives:
                if self.selected_id and (not group or e.get("group_name")!=group):
                    continue
                rows.append({
                   "name":e.get("name",""),"title":e.get("title",""),
                   "dealership":e.get("group_name",""),"email":e.get("work_email",""),
                   "review_status":e.get("verification","needs review"),
                   "source_urls":e.get("source_url",""),
                   "type":"Dealer-group executive"
                })
        if mode==4:
            rows.extend({
                "name":x.get("name",""),"title":x.get("title",""),
                "dealership":x.get("dealership",""),"email":x.get("email",""),
                "review_status":x.get("verification","needs review"),
                "source_urls":x.get("source_url",""),"type":"Contact evidence",
                "contact_evidence_id":x.get("id",""),
                "context":x.get("context",""),
                "confidence":x.get("confidence",0),
                "source_kind":x.get("source_kind",""),
            } for x in self.evidence if
               x.get("verification")=="needs review" and self.in_scope(x))
        if mode==5:
            rows.extend({
                "name":x["name"],"title":x["title"],
                "dealership":x["dealership"],"email":x["email"],
                "review_status":"PREDICTED — NOT VERIFIED",
                "type":"Inferred work email",
                "confidence":x["confidence"],
                "confidence_label":x["confidence_label"],
                "support":x["support"],"donors":x["donors"],
                "pattern":x["pattern"],
                "donor_evidence":x["donor_evidence"],
                "dealer_id":x["dealer_id"],
                "source_urls":"",
            } for x in self.inferred if self.in_scope(x))
        if q:
            rows=[x for x in rows if q in " ".join(
                text(x,k) for k in ("name","title","dealership","email")).casefold()]
        self.fill_table(self.people_table,self.people_model,rows)
        self.person_selected()

    def person_selected(self,*_):
        p=self.current_record(self.people_table,self.people_model)
        reviewable=bool(p and text(p,"type")=="Contact evidence"
                        and text(p,"contact_evidence_id"))
        if hasattr(self,"confirm_evidence_button"):
            self.confirm_evidence_button.setEnabled(reviewable)
            self.reject_evidence_button.setEnabled(reviewable)
            for button in (self.confirm_evidence_button,self.reject_evidence_button):
                button.setToolTip(
                    "Select an unverified source-evidence entry to review this contact."
                    if not reviewable else
                    "Review the original public source before making this decision.")
        if not p:
            if self.people_kind.currentIndex()==5:
                self.people_detail.setHtml(
                    "<h3>Inferred work-email patterns</h3>"
                    "<p>No predictions are available for this selected dealership. "
                    "The engine needs at least one published name-linked "
                    "professional email at that particular dealership "
                    "before suggesting candidates.</p>"
                    "<p>Select another dealership or All Central Florida dealerships "
                    "to view supported predictions.</p>")
            else:
                self.people_detail.setHtml(
                    "<h3>Person</h3><p>Select a record to inspect its source.</p>")
            return
        html="<h2>"+escape(text(p,"name"))+"</h2><p>"+escape(text(p,"title"))+"<br/>"+escape(text(p,"dealership"))+"</p>"
        mail_label=("Inferred email (NOT VERIFIED)" if text(p,"type")=="Inferred work email"
                    else "Published professional work email")
        html+="<p><b>"+mail_label+":</b> "+escape(text(p,"email") or "Not published")+"</p>"
        html+="<p>Verification: "+escape(text(p,"review_status"))+"</p>"
        if text(p,"type")=="Dealer-group executive":
            html+="<p>Group leadership record; the current role must be reconfirmed from official sources.</p>"
        if text(p,"type")=="Inferred work email":
            html+=("<p style='color:#A16620'><b>PREDICTION ONLY — no proof that "
                   "this mailbox exists or belongs to this person.</b></p>"
                   "<p>Observed pattern: "+escape(text(p,"pattern"))+
                   "<br/>Heuristic confidence: "+escape(text(p,"confidence_label"))+
                   " ("+escape(text(p,"confidence"))+"/100; not a measured probability)"+
                   "<br/>Matching published examples: "+escape(text(p,"support"))+
                   " out of "+escape(text(p,"donors"))+
                   " known work email addresses at this dealership/domain.</p>")
            donors=get(p,"donor_evidence") or []
            if donors:
                html+="<h3>Original published examples</h3>"
                for item in donors[:5]:
                    label=escape(item.get("name"))+" — "+escape(item.get("email"))
                    source=item.get("source","")
                    if source.startswith(("https://","http://")):
                        html+="<p><a href='"+escape(source)+"'>"+label+"</a></p>"
                    else:
                        html+="<p>"+label+"</p>"
            html+=("<p>Predictions never enter verified-contact exports or "
                   "automated contact actions. Verify the address directly "
                   "through an authorized business source before treating it as real.</p>")
        if text(p,"type")=="Contact evidence":
            html+=("<p><b>Evidence confidence:</b> "+escape(text(p,"confidence"))+
                   "/100<br/><b>Source type:</b> "+escape(text(p,"source_kind"))+
                   "<br/><b>Published context:</b> "+escape(text(p,"context"))+"</p>"
                   "<p>Third-party sources are not accepted automatically; "
                   "use Confirm Evidence only after checking the named professional "
                   "and their direct published email on the source page.</p>")
        url=text(p,"source_urls").split(" | ")[0]
        if url.startswith(("http://","https://")):
            html+='<p><a href="'+escape(url)+'">VERIFY ON PUBLIC SOURCE</a></p>'
        self.people_detail.setHtml(html)

    def rebuild_predictions(self):
        try:
            result=self.email_inference.rebuild()
            self._inference_signature=None
            self.reload()
            self.people_kind.setCurrentIndex(5)
            self.statusBar().showMessage(
                str(result["candidates"])+
                " inferred professional-email hypotheses generated; NONE are verified.",15000)
        except Exception as exc:
            QMessageBox.warning(self,"Inference update failed",str(exc))

    def export_work_emails(self):
        path,_=QFileDialog.getSaveFileName(
            self,"Export verified published work emails",
            str(ROOT/"published_dealership_work_emails.csv"),"CSV Files (*.csv)")
        if not path:
            return
        blocked={k.casefold() for k in self.repo.suppressed()}
        items=[]
        seen=set()
        for p in self.people:
            if not p.email or not self.in_scope(p):
                continue
            if p.review_status in ("incorrect","do not contact"):
                continue
            if p.email.casefold() in blocked:
                continue
            identity=(p.dealer_id,p.name.casefold(),p.email.casefold())
            if identity in seen:
                continue
            seen.add(identity)
            items.append({
                "dealership":p.dealership,"name":p.name,
                "job_title":p.title,"published_work_email":p.email,
                "source_url":p.source_urls,
                "email_source":p.email_provenance,
                "review_status":p.review_status,
            })
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as file:
                columns=("dealership","name","job_title","published_work_email",
                         "source_url","email_source","review_status")
                writer=csv.DictWriter(file,fieldnames=columns)
                writer.writeheader()
                for row in items:
                    sanitized={k:("'"+str(v) if isinstance(v,str)
                          and v.startswith(("=","+","-","@")) else v)
                               for k,v in row.items()}
                    writer.writerow(sanitized)
            self.statusBar().showMessage(
                f"Exported {len(items):,} published professional contacts",17000)
        except OSError as exc:
            QMessageBox.warning(self,"Contact export failed",str(exc))

    def research_source_csv(self):
        selected,_=QFileDialog.getOpenFileName(
            self,"Choose approved public source list",
            str(ROOT),"CSV Files (*.csv)")
        if not selected:
            return
        try:
            with open(selected,newline="",encoding="utf-8-sig") as source:
                headers=set(csv.DictReader(source).fieldnames or ())
            if not {"dealer_id","source_url"}.issubset(headers):
                QMessageBox.warning(
                    self,"Invalid source list",
                    "The CSV must include dealer_id and source_url columns. "
                    "External matches require manual verification.")
                return
        except OSError as exc:
            QMessageBox.warning(self,"Cannot open source list",str(exc))
            return
        self.research_emails(source_csv=selected)

    def review_evidence(self,status):
        row=self.current_record(self.people_table,self.people_model)
        evidence_id=text(row,"contact_evidence_id") if row else ""
        if not evidence_id:
            self.statusBar().showMessage(
                "Select an entry from Evidence pending review first",11000)
            return
        if status=="confirmed":
            answer=QMessageBox.question(
                self,"Verify published work contact",
                "Have you checked that the source explicitly publishes this "
                "professional email for the selected person and dealership?",
                QMessageBox.Yes|QMessageBox.No)
            if answer!=QMessageBox.Yes:
                return
        self.contact_store.review(evidence_id,status)
        self.reload()
        self.statusBar().showMessage("Contact evidence marked "+status,10000)

    def research_emails(self,source_csv=""):
        running=subprocess.run(
            ["pgrep","-f","(contact_discovery.py|--worker contact_discovery).*--folder"],
            capture_output=True,text=True)
        if running.returncode==0:
            QMessageBox.information(self,"Contact discovery active",
                "Another public-source contact research pass is already running. "
                "New source evidence will appear as it is saved.")
            return
        scope=self.selected_dealer()
        description=("this dealership" if scope else
                     "all dealerships with completed public staff scans")
        answer=QMessageBox.question(self,"Research published professional emails",
            "Explore permitted staff, management, leadership, company-news, "
            "official-linked business directories and public PDF sources for "+
            description+"? Only explicitly published professional emails are "
            "accepted automatically. Other contacts require source review.",
            QMessageBox.Yes|QMessageBox.No)
        if answer!=QMessageBox.Yes:
            return
        cmd=self.worker_command(
             "contact_discovery","--folder",str(ROOT),
             "--pages","18","--delay","3",
             "--pdf","--linked-business-sources")
        if scope:
            cmd.extend(["--dealer-id",scope.id])
        else:
            cmd.append("--all-websites")
        if source_csv and isinstance(source_csv,str):
            cmd.extend(["--source-csv",source_csv])
        if __import__("os").environ.get("BRAVE_SEARCH_API_KEY"):
            cmd.append("--search-index")
        path=ROOT/"contact_discovery.log"
        try:
            with path.open("a",encoding="utf-8") as stream:
                proc=subprocess.Popen(cmd,cwd=HERE,
                     stdin=subprocess.DEVNULL,stdout=stream,
                     stderr=subprocess.STDOUT,start_new_session=True)
            self.statusBar().showMessage(
                "Public professional contact discovery started • process "+str(proc.pid),15000)
        except OSError as exc:
            QMessageBox.warning(self,"Cannot start contact research",str(exc))

    def update_market(self,*_):
        mode=self.market_type.currentIndex()
        rows=[]
        for c in self.cars:
            if not self.in_scope(c) or c.get("market_estimate") is None:continue
            if mode==0 and c.get("confidence") not in ("Medium","High"):continue
            if mode==2 and (c.get("gap_pct") is None or c["gap_pct"]>=-5):continue
            rows.append(c)
        rows.sort(key=lambda r:r.get("gap_pct",999))
        self.fill_table(self.market_table,self.market_model,rows)
        self.market_selected()

    def market_selected(self,*_):
        self.market_detail.setHtml(self.vehicle_html(
            self.current_record(self.market_table,self.market_model)))

    def update_feed(self,*_):
        run=self.inventory.run_status()
        state={}
        file=ROOT/"inventory_feed_state.json"
        if file.exists():
            try:state=json.loads(file.read_text())
            except (OSError,ValueError):pass
        schedule=Path.home()/"Library"/"LaunchAgents"/"com.dealeratlas.inventory-refresh.plist"
        now=datetime.now()
        future=[now.replace(hour=hour,minute=0,second=0,microsecond=0)
                for hour in (8,14,20)]
        due=min(t if t>now else t+timedelta(days=1) for t in future)
        indexed=sum(c.get("listings_found",0)>0 for c in self.coverage)
        blocked=sum("blocked" in c.get("status","") for c in self.coverage)
        new_indexed=sum(x.get("listings",0)>0 for x in self.new_coverage)
        new_checked=len(self.new_coverage)
        info=("<h3>Schedule — Mac local Eastern time</h3>"
              "<p><b>Morning:</b> 8:00 AM<br/><b>Afternoon:</b> 2:00 PM<br/>"
              "<b>Evening:</b> 8:00 PM</p>"
              "<p><b>Next scheduled:</b> "+escape(due.strftime("%A %I:%M %p"))+
              "<br/><b>launchd installed:</b> "+("Yes" if schedule.exists() else "Not installed")+
              "<br/><b>Current job:</b> "+escape(state.get("status") or run.get("state") or "None")+
              "<br/><b>Last successful run:</b> "+escape(state.get("last_success_utc") or "Not yet")+
              "<br/><b>Dealers processed:</b> "+str(run.get("dealers_done",0))+
              " of "+str(run.get("dealers_total",0))+"</p>"
              "<h3>Coverage by feed</h3><p>Used/CPO dealerships with indexed listings: "+
              str(indexed)+"<br/>New vehicle dealerships with indexed listings: "+
              str(new_indexed)+"<br/>New-vehicle dealerships checked: "+
              str(new_checked)+"<br/>Used/CPO blocked or inaccessible: "+
              str(blocked)+"</p>"
              "<p><b>These are published inventory listings, not completed sales.</b></p>"
              "<p>Manual Refresh Now bypasses recency limits. If a scan is running, "
              "one additional refresh is queued, not run simultaneously.</p>"
              "<p>Scheduled collection requires the Mac to be powered on and a user session available. "
              "It cannot provide cloud 24/7 guarantees.</p>")
        log=ROOT/"inventory_service.log"
        if log.exists():
            try:tail="\n".join(log.read_text(errors="replace").splitlines()[-17:])
            except OSError:tail=""
            info+="<h3>Recent process log</h3><pre>"+escape(tail)+"</pre>"
        self.feed_detail.setHtml(info)

    def configure_schedule(self,enable):
        if self.demo_mode:
            QMessageBox.information(self,"Synthetic demo",
                "Scheduled live collection is disabled for fictional data.")
            return
        question=(
            "Enable scheduled local inventory refresh at 8 AM, 2 PM, and 8 PM? "
            "This replaces any previous Dealer Atlas inventory LaunchAgent, "
            "keeps a backup, and only runs when this Mac's user session is available."
            if enable else
            "Disable the automatic Dealer Atlas inventory schedule on this Mac? "
            "Existing research data and manually run collection remain available.")
        if QMessageBox.question(self,"Confirm local refresh schedule",
                question,QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes:
            return
        try:
            if enable:
                if getattr(sys,"frozen",False):
                    path=install_daily_schedule(sys.executable,ROOT,True)
                else:
                    exe=HERE/".venv"/"bin"/"python"
                    path=install_daily_schedule(
                        str(exe if exe.exists() else Path(sys.executable)),
                        ROOT,False,source_script=HERE/"inventory_service.py")
                message="Installed local refresh schedule: "+str(path)
            else:
                disable_daily_schedule()
                message="Disabled the scheduled local inventory job."
            self.statusBar().showMessage(message,16000)
            self.update_feed()
        except Exception as exc:
            QMessageBox.warning(self,"Schedule change failed",str(exc))

    def refresh_now(self,*_):
        if self.demo_mode:
            QMessageBox.information(self,"Synthetic demo","Live collection is disabled in demo mode.")
            return
        cmd=self.worker_command("inventory_service","--mode","manual")
        try:
            with (ROOT/"inventory_service.log").open("a") as stream:
                proc=subprocess.Popen(cmd,cwd=HERE,stdout=stream,
                                      stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL,start_new_session=True)
            self.statusBar().showMessage("Manual inventory refresh requested • PID "+str(proc.pid),20000)
            self.goto(5)
        except Exception as error:
            QMessageBox.warning(self,"Refresh failed",str(error))

    def reprice(self,*_):
        try:
            result=self.market.evaluate_all()
            self.statusBar().showMessage(
                str(result["rated"])+" listings have comparable market signals",15000)
            self.reload()
        except Exception as exc:
            QMessageBox.warning(self,"Market analysis",str(exc))

    def open_file(self,path):
        if path.exists():subprocess.Popen(["open",str(path)])
        else:QMessageBox.information(self,"Not found",str(path)+" has not been created yet.")

def main():
    if "--worker" in sys.argv:
        import runpy
        marker=sys.argv.index("--worker")
        modules={"inventory_service","inventory_crawl","new_inventory",
                 "florida_discovery","vin_enrichment","contact_discovery",
                 "pricing_validation","local_api"}
        if marker+1>=len(sys.argv) or sys.argv[marker+1] not in modules:
            raise SystemExit("Unsupported Dealer Atlas worker.")
        module=sys.argv[marker+1]
        remaining=sys.argv[marker+2:]
        sys.argv=[module]+remaining
        if getattr(sys,"frozen",False):
            os.environ["DEALER_ATLAS_FROZEN_EXECUTABLE"]=sys.executable
        runpy.run_module(module,run_name="__main__",alter_sys=False)
        return 0
    headless="--self-test" in sys.argv
    if headless:
        sys.argv.remove("--self-test")
    app=QApplication(sys.argv)
    app.setApplicationName("Dealer Atlas")
    app.setStyle("Fusion")
    window=DealerAtlas()
    window.show()
    if headless:
        app.processEvents()
        assert window.stack.count()==9
        window.goto(8)
        app.processEvents()
        assert window.research_center.tabs.count()==3
        window.goto(7)
        app.processEvents()
        assert window.florida_model.rowCount()==67
        print("DEALER_ATLAS_SELF_TEST_PASS: 9 workspaces, 3 research tabs, 67 counties",flush=True)
        window.close()
        return 0
    return app.exec()

if __name__=="__main__":
    raise SystemExit(main())
