"""Dealer Atlas local comparison and report helpers."""
from pathlib import Path
def report_path(folder):
    output=Path(folder)/"reports"
    output.mkdir(parents=True,exist_ok=True)
    return output
from PySide6.QtWidgets import (
    QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTextEdit,
    QDialogButtonBox,QTableWidget,QTableWidgetItem,QHeaderView,QMessageBox
)

def display(value):
    return "Not published" if value is None or str(value).strip()=="" else str(value)

class VehicleComparisonDialog(QDialog):
    FIELDS=(
        ("Year","year"),("Make","make"),("Model","model"),("Trim","trim"),
        ("Type","condition"),("Asking price","price"),("MSRP","msrp"),
        ("Mileage","mileage"),("Dealer","dealership"),("Location","city"),
        ("VIN","vin"),("Stock number","stock"),("Market signal","deal_rating"),
        ("Confidence","confidence"),("Comparable vehicles","comp_count"),
        ("Asking gap","gap_pct"),("Last seen","last_seen_utc"),
        ("Original listing","listing_url")
    )
    def __init__(self,records,parent=None):
        super().__init__(parent)
        if len(records) not in (2,3):
            raise ValueError("Select two or three vehicle records to compare.")
        self.setWindowTitle("Dealer Atlas | Vehicle comparison")
        self.resize(1050,680)
        layout=QVBoxLayout(self);layout.setContentsMargins(24,24,24,18)
        title=QLabel("Vehicle Comparison");title.setObjectName("heading")
        layout.addWidget(title)
        hint=QLabel(
            "Publicly advertised asking prices, not verified transaction prices. "
            "Vehicle condition and option differences may be unknown.")
        hint.setWordWrap(True);hint.setObjectName("muted")
        layout.addWidget(hint)
        table=QTableWidget(len(self.FIELDS),len(records)+1)
        table.setHorizontalHeaderLabels(
            ["ATTRIBUTE"]+[
                "VEHICLE "+str(i)+": "+str(r.get("make",""))+" "+str(r.get("model",""))
                for i,r in enumerate(records,1)])
        table.verticalHeader().hide()
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setAlternatingRowColors(True)
        for idx,(caption,key) in enumerate(self.FIELDS):
            table.setItem(idx,0,QTableWidgetItem(caption))
            for col,car in enumerate(records,1):
                value=car.get(key)
                if key in ("price","msrp") and isinstance(value,(int,float)):
                    value=chr(36)+"{:,.0f}".format(value)
                elif key=="gap_pct" and isinstance(value,(int,float)):
                    value="{:+.1f}%".format(value)
                table.setItem(idx,col,QTableWidgetItem(display(value)))
        table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Fixed)
        table.setColumnWidth(0,210)
        for col in range(1,len(records)+1):
            table.horizontalHeader().setSectionResizeMode(col,QHeaderView.Stretch)
        table.verticalHeader().setDefaultSectionSize(31)
        layout.addWidget(table,1)
        close=QPushButton("CLOSE");close.setObjectName("secondary")
        close.clicked.connect(self.accept)
        controls=QHBoxLayout();controls.addStretch();controls.addWidget(close)
        layout.addLayout(controls)

class ResearchNoteDialog(QDialog):
    def __init__(self,name,previous="",parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dealer Atlas | Research note")
        self.resize(610,420)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(24,24,24,24)
        heading=QLabel("Research Note — "+str(name))
        heading.setObjectName("heading");heading.setWordWrap(True)
        layout.addWidget(heading)
        label=QLabel(
            "Saved locally. Do not include customer information, passwords or "
            "private dealership CRM exports.")
        label.setWordWrap(True);label.setObjectName("muted")
        layout.addWidget(label)
        self.editor=QTextEdit()
        self.editor.setObjectName("noteEditor")
        self.editor.setPlainText(previous)
        self.editor.setPlaceholderText(
            "Research findings, evidence limitations and next steps…")
        layout.addWidget(self.editor,1)
        controls=QDialogButtonBox(
            QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        controls.accepted.connect(self.validate)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)
    def validate(self):
        value=self.editor.toPlainText().strip()
        if not value or len(value)>12000:
            QMessageBox.warning(self,"Check research note",
                                "Enter 1 to 12,000 characters.")
            return
        self.accept()

def report_dossier(folder,dealer,profile,cars,people,quality):
    """Write a local-only dealership dossier, omitting inferred email candidates."""
    import html
    import re
    from datetime import datetime, timezone
    base=report_path(folder)
    filename=re.sub(r"[^a-z0-9]+","-",dealer.name.casefold()).strip("-")[:55]
    path=base/(filename+"-"+str(dealer.id)[:12]+".html")
    def escape(value):
        return html.escape(display(value),quote=True)
    def table(rows):
        return "<table>"+"".join(
            "<tr><td>"+escape(k)+"</td><td>"+escape(v)+"</td></tr>"
            for k,v in rows)+"</table>"
    dealer_cars=[x for x in cars if x.get("dealer_id")==dealer.id]
    fields=[
        ("Dealer",dealer.name),("City",dealer.city),("County",dealer.county),
        ("Brand",dealer.brand),("Street address",profile.get("address") or dealer.address),
        ("Main phone",profile.get("phone")),
        ("Sales phone",profile.get("sales_phone")),
        ("Service phone",profile.get("service_phone")),
        ("Business email",profile.get("business_email")),
        ("Group",profile.get("group_name")),
        ("Website",dealer.website),
        ("Original business source",profile.get("source_url")),
        ("Franchise review status",(quality or {}).get("status")),
    ]
    counts=[("New vehicle advertisements",sum(x.get("condition")=="new" for x in dealer_cars)),
            ("Used vehicle advertisements",sum(x.get("condition")=="used" for x in dealer_cars)),
            ("Dealer-labeled CPO advertisements",sum(x.get("condition")=="certified" for x in dealer_cars))]
    contacts=sorted(
        [p for p in people if p.dealer_id==dealer.id],key=lambda p:p.name.casefold())
    styles=(
        "body{font:14px Helvetica,Arial;color:#213747;background:#F4F6F8;margin:0}"
        "header{background:#173246;color:#fff;padding:36px 7%}"
        "main{max-width:1000px;margin:25px auto;padding:0 25px}"
        "section{padding:22px;background:#fff;border:1px solid #DEE6EB;"
        "border-radius:6px;margin:18px 0}h2{color:#173246;font-size:18px}"
        "table{width:100%;border-collapse:collapse}td,th{padding:10px;"
        "border-bottom:1px solid #E7EDF1;text-align:left}"
    )
    parts=[
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<title>"+escape(dealer.name)+" | Dealer Atlas</title>",
        "<style>"+styles+"</style></head><body>",
        "<header><small>DEALER ATLAS / FLORIDA RESEARCH</small><h1>"+
        escape(dealer.name)+"</h1><p>"+escape(datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"))+"</p></header><main>",
        "<section><h2>Published business information</h2>"+table(fields)+"</section>",
        "<section><h2>Observed inventory advertisements</h2>"+table(counts)+
        "<p>Public advertisements do not prove actual stock or completed sales.</p></section>",
        "<section><h2>Published professional staff</h2><table>",
        "<tr><th>Name</th><th>Role</th><th>Published work email</th></tr>",
    ]
    for person in contacts:
        parts.append(
            "<tr><td>"+escape(person.name)+"</td><td>"+
            escape(person.title)+"</td><td>"+escape(person.email)+
            "</td></tr>")
    parts.extend([
        "</table><p>Unverified inferred email addresses are excluded.</p></section>",
        "<section><h2>Data sources and limitations</h2>",
        "<p>This research report captures data available in the local database. "
        "Licensing, inventory and personnel data may be incomplete or stale. "
        "Dealer-advertised pricing is not a sale-price valuation.</p></section>",
        "</main></body></html>"
    ])
    path.write_text("".join(parts),encoding="utf-8")
    return path

from PySide6.QtCore import Qt,QAbstractTableModel,QSortFilterProxyModel
from PySide6.QtWidgets import QTableView,QLineEdit,QComboBox,QTextBrowser
import html

class LicenseRecordModel(QAbstractTableModel):
    FIELDS=(
        ("name","DEALERSHIP"),
        ("license_type","CLASS"),
        ("license_number","LICENSE #"),
        ("county","COUNTY"),
        ("city","CITY"),
        ("license_status","SOURCE STATUS"),
    )
    def __init__(self,rows,parent=None):
        super().__init__(parent)
        self.rows=rows
    def rowCount(self,parent=None):
        return len(self.rows)
    def columnCount(self,parent=None):
        return len(self.FIELDS)
    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if orientation==Qt.Horizontal and role==Qt.DisplayRole:
            return self.FIELDS[section][1]
    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():return None
        row=self.rows[index.row()]
        value=row.get(self.FIELDS[index.column()][0],"")
        if role==Qt.DisplayRole:return str(value or "")
        if role==Qt.UserRole:return str(value or "").casefold()

class LicenseRecordProxy(QSortFilterProxyModel):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.search=""
        self.license_class=""
    def filterAcceptsRow(self,source_row,parent):
        item=self.sourceModel().rows[source_row]
        if self.license_class and item["license_type"]!=self.license_class:
            return False
        if self.search:
            combined=" ".join(str(item.get(key,"")) for key in
                ("name","license_number","city","county","address","license_status"))
            if self.search not in combined.casefold():
                return False
        return True

class LicenseRegistryDialog(QDialog):
    def __init__(self,registry,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dealer Atlas | Florida licensed dealer records")
        self.resize(1140,750)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(22,22,22,22)
        title=QLabel("Florida Licensing Source Register")
        title.setObjectName("heading")
        layout.addWidget(title)
        description=QLabel(
            "Official source snapshots imported into the local research database. "
            "Check license status and snapshot dates before relying on a record. "
            "Web-discovered dealers are stored separately.")
        description.setWordWrap(True)
        description.setObjectName("muted")
        layout.addWidget(description)
        controls=QHBoxLayout()
        self.search=QLineEdit()
        self.search.setPlaceholderText("Find dealer, license number, county or city…")
        controls.addWidget(self.search,1)
        self.kind=QComboBox()
        self.kind.addItems(("All license classes","Franchise VF","Independent VI",
                            "Wholesale VW","Auction VA","Salvage SD","Service SF"))
        controls.addWidget(self.kind)
        layout.addLayout(controls)
        rows=registry.entries(limit=100000)
        self.model=LicenseRecordModel(rows,self)
        self.proxy=LicenseRecordProxy(self)
        self.proxy.setSourceModel(self.model)
        self.table=QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setEditTriggers(QTableView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setColumnWidth(0,285)
        self.table.setColumnWidth(1,90)
        self.table.setColumnWidth(2,150)
        self.table.setColumnWidth(3,130)
        self.table.setColumnWidth(4,150)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table,1)
        self.detail=QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setMaximumHeight(120)
        layout.addWidget(self.detail)
        footer=QHBoxLayout()
        self.count_label=QLabel()
        self.count_label.setObjectName("muted")
        footer.addWidget(self.count_label,1)
        close=QPushButton("CLOSE")
        close.setObjectName("secondary")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        layout.addLayout(footer)
        self.search.textChanged.connect(self.refresh)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.table.selectionModel().selectionChanged.connect(self.selected)
        self.refresh()

    def refresh(self,*_):
        self.proxy.search=self.search.text().strip().casefold()
        idx=self.kind.currentIndex()
        self.proxy.license_class=("" if idx==0 else
                                  ("VF","VI","VW","VA","SD","SF")[idx-1])
        self.proxy.invalidateFilter()
        self.count_label.setText(
            str(self.proxy.rowCount())+" source records shown out of "+
            str(self.model.rowCount())+" imported licensing entries")
        if self.proxy.rowCount()>0:
            self.table.selectRow(0)
        else:
            self.detail.setHtml(
                "<p>No matching records. An empty register does not mean "
                "there are no licensed dealers in Florida. Import a current "
                "official FLHSMV source snapshot to populate it.</p>")

    def selected(self,*_):
        selected=self.table.currentIndex()
        if not selected.isValid():return
        index=self.proxy.mapToSource(selected)
        if not index.isValid():return
        item=self.model.rows[index.row()]
        def e(value):return html.escape(str(value or "Not supplied"))
        link=item.get("source_url","")
        source=("<a href='"+html.escape(link,quote=True)+"'>Original licensing source</a>"
                if link.startswith(("https://","http://")) else "Source unavailable")
        self.detail.setHtml(
            "<b>"+e(item["name"])+"</b> &nbsp; "+e(item["license_type"])+
            " · "+e(item["license_number"])+"<br/>"+
            e(item["address"])+" · "+e(item["city"])+", "+e(item["county"])+
            " County, FL<br/>"
            "Source-reported status: "+e(item["license_status"])+
            " · Snapshot: "+e(item["source_date"])+
            " · "+source)
