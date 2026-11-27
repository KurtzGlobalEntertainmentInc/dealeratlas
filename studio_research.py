"""Commercial Dealer Atlas research center: watchlists, reports and licensing."""
from __future__ import annotations

import webbrowser
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,
    QLineEdit,QTableWidget,QTableWidgetItem,QTabWidget,QSplitter,
    QInputDialog,QMessageBox,QHeaderView
)
from watch_intelligence import WatchIntelligence
from license_reconciliation import LicenseMatcher
from research_reporting import ReportSuite
from florida_statewide import FLORIDA_COUNTIES


def table(headers):
    widget=QTableWidget()
    widget.setColumnCount(len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.setAlternatingRowColors(True)
    widget.setEditTriggers(QTableWidget.NoEditTriggers)
    widget.setSelectionBehavior(QTableWidget.SelectRows)
    widget.setSelectionMode(QTableWidget.SingleSelection)
    widget.verticalHeader().hide()
    widget.verticalHeader().setDefaultSectionSize(36)
    widget.horizontalHeader().setStretchLastSection(True)
    widget.setSortingEnabled(False)
    return widget


def populate(widget,records,columns):
    widget.setRowCount(0)
    for i,record in enumerate(records):
        widget.insertRow(i)
        for j,column in enumerate(columns):
            value=record.get(column)
            if column in ("old_price","new_price") and isinstance(value,int):
                value=chr(36)+format(value,",")
            item=QTableWidgetItem("" if value is None else str(value))
            if j==0:item.setData(Qt.UserRole,record)
            widget.setItem(i,j,item)


class ResearchCenter(QWidget):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.watch=WatchIntelligence(owner.workspace_store.folder)
        self.matcher=LicenseMatcher(owner.workspace_store.folder)
        self.reporter=ReportSuite(owner.workspace_store.folder)
        self.tabs=QTabWidget()
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.tabs)
        self.build_watches()
        self.build_reports()
        self.build_license_review()

    def button(self,label,fn,primary=False):
        widget=QPushButton(label)
        widget.setObjectName("primary" if primary else "secondary")
        widget.clicked.connect(fn)
        return widget

    def heading(self,title,subtitle):
        group=QVBoxLayout()
        main=QLabel(title);main.setObjectName("heading")
        info=QLabel(subtitle);info.setObjectName("muted");info.setWordWrap(True)
        group.addWidget(main);group.addWidget(info)
        return group

    def build_watches(self):
        page=QWidget();layout=QVBoxLayout(page)
        layout.setContentsMargins(2,9,2,2);layout.setSpacing(12)
        layout.addLayout(self.heading(
            "Competitor Watchlists",
            "Follow dealerships or inventory models; only newly observed public "
            "listing and asking-price changes are recorded. No sales are inferred."))
        self.watch_empty=QLabel(
            "GET STARTED   ·   Choose a dealership or vehicle criteria, then Create Watch. "
            "Dealer Atlas records the first snapshot without raising old alerts. "
            "New observations appear after future inventory refreshes.")
        self.watch_empty.setObjectName("emptyHint")
        self.watch_empty.setWordWrap(True)
        self.watch_empty.setMinimumHeight(66)
        layout.addWidget(self.watch_empty)
        controls=QHBoxLayout()
        self.dealer=QComboBox();self.dealer.setMinimumWidth(205)
        controls.addWidget(self.dealer,2)
        self.make=QLineEdit();self.make.setPlaceholderText("Make, optional")
        controls.addWidget(self.make,1)
        self.model=QLineEdit();self.model.setPlaceholderText("Model, optional")
        controls.addWidget(self.model,1)
        self.condition=QComboBox()
        self.condition.addItems(("All types","New","Used","CPO"))
        controls.addWidget(self.condition)
        self.ceiling=QLineEdit();self.ceiling.setPlaceholderText("Max price, optional")
        self.ceiling.setMaximumWidth(130);controls.addWidget(self.ceiling)
        controls.addWidget(self.button("CREATE WATCH",self.create_watch,True))
        layout.addLayout(controls)
        summary=QHBoxLayout()
        self.watch_summary=QLabel("")
        self.watch_summary.setObjectName("muted")
        summary.addWidget(self.watch_summary,1)
        summary.addWidget(self.button("CHECK LOCAL CHANGES",self.capture))
        summary.addWidget(self.button("MARK ALL READ",self.mark_read))
        summary.addWidget(self.button("REMOVE SELECTED WATCH",self.remove_watch))
        layout.addLayout(summary)
        split=QSplitter(Qt.Vertical)
        self.watch_table=table(("WATCHLIST","DEALERSHIP","MAKE","MODEL","TYPE","ENABLED"))
        self.watch_table.setMinimumHeight(150)
        split.addWidget(self.watch_table)
        self.event_table=table((
            "OBSERVED UTC","SIGNAL","VEHICLE","DEALERSHIP",
            "BEFORE","AFTER","WATCHLIST"))
        split.addWidget(self.event_table)
        split.setSizes([200,375])
        layout.addWidget(split,1)
        actions=QHBoxLayout()
        actions.addWidget(self.button("OPEN EVENT SOURCE",self.open_event_source))
        actions.addWidget(self.button("EXPORT EVENT CSV",
                                      lambda:self.export_report("events")))
        actions.addStretch(1)
        layout.addLayout(actions)
        self.tabs.addTab(page,"Watchlists && Activity")

    def build_reports(self):
        page=QWidget();v=QVBoxLayout(page)
        v.setContentsMargins(8,12,8,8);v.setSpacing(16)
        v.addLayout(self.heading(
            "Research Reports",
            "Offline HTML reports designed for evidence review, business "
            "presentations and professional research. Open reports in your browser "
            "and print to PDF using the browser's built-in print command."))
        county=QHBoxLayout()
        title=QLabel("Florida county intelligence");title.setObjectName("heading")
        county.addWidget(title,1)
        self.county=QComboBox()
        self.county.addItems(FLORIDA_COUNTIES)
        self.county.setMinimumWidth(200)
        county.addWidget(self.county)
        county.addWidget(self.button("GENERATE COUNTY REPORT",lambda:self.export_report("county"),True))
        v.addLayout(county)
        details=QLabel(
            "Counties include source-backed dealership discovery, advertised "
            "inventory, make distribution, price summaries and licensing caveats.")
        details.setObjectName("muted");details.setWordWrap(True)
        v.addWidget(details)
        group=QHBoxLayout()
        heading=QLabel("Dealership comparison");heading.setObjectName("heading")
        group.addWidget(heading,1)
        self.compare_dealers=[QComboBox() for _ in range(3)]
        for box in self.compare_dealers:
            box.setMinimumWidth(165);group.addWidget(box)
        group.addWidget(self.button("GENERATE COMPARISON",lambda:self.export_report("comparison")))
        v.addLayout(group)
        details=QLabel(
            "Compare two or three dealership candidates. Counts reflect "
            "advertisements, not transactions or dealer profitability.")
        details.setObjectName("muted");details.setWordWrap(True)
        v.addWidget(details)
        row=QHBoxLayout()
        row.addWidget(self.button("WATCHLIST ACTIVITY REPORT",
                                  lambda:self.export_report("watchlist")))
        row.addWidget(self.button("WATCHLIST EVENTS CSV",
                                  lambda:self.export_report("events")))
        row.addWidget(self.button("OPEN LOCAL REPORT FOLDER",self.open_report_folder))
        row.addStretch(1);v.addLayout(row)
        self.report_message=QLabel(
            "Reports are generated locally; no data is submitted to a cloud service.")
        self.report_message.setObjectName("muted")
        self.report_message.setWordWrap(True);v.addWidget(self.report_message)
        v.addStretch(1)
        self.recent_title=QLabel("Recent Local Reports")
        self.recent_title.setObjectName("heading")
        v.addWidget(self.recent_title)
        self.recent_reports=table(("REPORT FILE","GENERATED UTC","SIZE"))
        self.recent_reports.setMinimumHeight(210)
        v.addWidget(self.recent_reports,1)
        v.addWidget(self.button("OPEN SELECTED REPORT",self.open_recent_report))
        self.tabs.addTab(page,"Reporting && Comparison")

    def build_license_review(self):
        page=QWidget();v=QVBoxLayout(page)
        v.setContentsMargins(5,10,5,5);v.setSpacing(12)
        v.addLayout(self.heading(
            "Official License Reconciliation",
            "Candidate matches between public dealership records and "
            "imported Florida licensing snapshots. Matching scores are research "
            "clues, not verified franchise status."))
        row=QHBoxLayout()
        self.license_status=QLabel()
        self.license_status.setObjectName("muted")
        row.addWidget(self.license_status,1)
        row.addWidget(self.button("EVALUATE MATCHES",self.update_licenses,True))
        row.addWidget(self.button("OPEN OFFICIAL SOURCE",self.open_license_source))
        row.addWidget(self.button("LINK REVIEWED MATCH",self.approve_match))
        row.addWidget(self.button("REJECT MATCH",self.reject_match))
        v.addLayout(row)
        self.matches=table(("STORE","LICENSE HOLDER","COUNTY","CLASS",
                             "SCORE","REVIEW","REASONS"))
        self.matches.setColumnWidth(0,190)
        self.matches.setColumnWidth(1,175)
        self.matches.setColumnWidth(2,95)
        self.matches.setColumnWidth(3,60)
        self.matches.setColumnWidth(4,60)
        self.matches.setColumnWidth(5,140)
        v.addWidget(self.matches,1)
        caution=QLabel(
            "A reviewer must compare the original source, current license "
            "status, legal entity and actual retail location. Linking records "
            "does not independently certify a currently active franchise.")
        caution.setObjectName("muted");caution.setWordWrap(True)
        v.addWidget(caution)
        self.tabs.addTab(page,"License Review")

    def refresh(self):
        if not hasattr(self.owner,"dealers"):return
        dealers=sorted(self.owner.dealers,key=lambda d:d.name.casefold())
        selection=self.dealer.currentData()
        self.dealer.blockSignals(True)
        self.dealer.clear()
        self.dealer.addItem("All dealerships","")
        for d in dealers:self.dealer.addItem(d.name+" · "+(d.city or "Unknown city"),d.id)
        for i in range(self.dealer.count()):
            if self.dealer.itemData(i)==selection:self.dealer.setCurrentIndex(i);break
        self.dealer.blockSignals(False)
        for box in self.compare_dealers:
            old=box.currentData()
            box.clear();box.addItem("Choose dealership","")
            for d in dealers:box.addItem(d.name+" · "+(d.city or "Unknown city"),d.id)
            for i in range(box.count()):
                if box.itemData(i)==old:box.setCurrentIndex(i);break
        self.update_watches()
        self.update_licenses()
        self.update_reports()

    def update_watches(self):
        watches=self.watch.watches()
        records=[]
        names={d.id:d.name for d in getattr(self.owner,"dealers",[])}
        for r in watches:
            records.append({**r,"dealer_name":names.get(r["dealer_id"],"All dealers")
                            if r["dealer_id"] else "All dealerships",
                            "state":"Enabled" if r["enabled"] else "Paused"})
        populate(self.watch_table,records,(
            "title","dealer_name","make","model","condition","state"))
        activity=self.watch.events(limit=500)
        enriched=[]
        for e in activity:
            enriched.append({**e,"kind_label":e["event_kind"].replace("_"," ").title()})
        populate(self.event_table,enriched,(
            "observed_utc","kind_label","vehicle","dealership",
            "old_price","new_price","watch_title"))
        summary=self.watch.summary()
        self.watch_empty.setVisible(not bool(watches))
        self.watch_summary.setText(
            str(summary["enabled_watches"])+" active watches  ·  "+
            str(summary["unread_events"])+" unread changes  ·  "+
            str(summary["events"])+" historical observations")

    def create_watch(self):
        text,ok=QInputDialog.getText(
            self,"New research watch","Name this research watchlist:")
        if not ok:return
        condition=("", "new", "used", "certified")[self.condition.currentIndex()]
        try:
            self.watch.create_watch(
                text,self.dealer.currentData() or "",
                self.make.text(),self.model.text(),condition,
                self.ceiling.text() or None)
            self.watch.snapshot(self.owner.cars)
            self.update_watches()
            self.owner.statusBar().showMessage(
                "Watchlist created and baseline recorded. Future changes appear here.",14000)
        except (ValueError,TypeError) as exc:
            QMessageBox.warning(self,"Cannot create watchlist",str(exc))

    def follow_dealer(self,dealer):
        try:
            title=dealer.name+" — Inventory"
            self.watch.create_watch(title,dealer_id=dealer.id)
            self.watch.snapshot(self.owner.cars)
            self.update_watches()
            self.tabs.setCurrentIndex(0)
            self.owner.goto(8)
        except ValueError as exc:
            QMessageBox.warning(self,"Cannot follow dealer",str(exc))

    def selected_record(self,widget):
        index=widget.currentRow()
        item=widget.item(index,0) if index>=0 else None
        return item.data(Qt.UserRole) if item is not None else None

    def remove_watch(self):
        row=self.selected_record(self.watch_table)
        if not row:return
        if QMessageBox.question(
            self,"Remove research watch","Remove '"+row["title"]+
            "' and its saved change events?",
            QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes:return
        self.watch.remove_watch(row["id"])
        self.update_watches()

    def mark_read(self):
        self.watch.mark_read()
        self.update_watches()

    def capture(self):
        result=self.watch.snapshot(self.owner.cars)
        self.update_watches()
        QMessageBox.information(self,"Inventory check completed",
            str(result["events_added"])+
            " new source observations captured. This compares locally "
            "indexed public listings, not live website availability.")

    def open_event_source(self):
        event=self.selected_record(self.event_table)
        if not event:return
        url=event.get("source_url","")
        if url.startswith(("https://","http://")):webbrowser.open(url)
        else:QMessageBox.information(self,"Source not recorded",
                                     "This event has no original listing URL.")

    def export_report(self,kind):
        try:
            if kind=="county":
                path=self.reporter.county_brief(self.county.currentText())
            elif kind=="watchlist":
                path=self.reporter.watchlist_brief()
            elif kind=="events":
                path=self.reporter.export_watch_events()
            elif kind=="comparison":
                ids=[box.currentData() for box in self.compare_dealers
                     if box.currentData()]
                if len(ids)!=len(set(ids)):
                    raise ValueError("Each dealership in the comparison must be different.")
                chosen=[d for d in self.owner.dealers if d.id in ids]
                path=self.reporter.dealer_comparison(chosen)
            else:raise ValueError("Unknown report.")
            self.owner.open_file(path)
            self.report_message.setText("Saved locally: "+str(path))
            self.update_reports()
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Report unavailable",str(exc))

    def update_reports(self):
        files=sorted(self.reporter.out.glob("*.html"),
                     key=lambda x:x.stat().st_mtime,reverse=True)[:30]
        rows=[]
        from datetime import datetime,timezone
        for file in files:
            when=datetime.fromtimestamp(
                file.stat().st_mtime,timezone.utc).strftime("%Y-%m-%d %H:%M")
            rows.append({"name":file.name,"when":when,
                         "size":str(round(file.stat().st_size/1024))+" KB",
                         "file":str(file)})
        populate(self.recent_reports,rows,("name","when","size"))
        if not rows:
            self.recent_title.setText("Recent Local Reports  ·  None generated yet")
        else:
            self.recent_title.setText(
                "Recent Local Reports  ·  "+str(len(rows))+" shown")

    def open_recent_report(self):
        selected=self.selected_record(self.recent_reports)
        if selected:
            from pathlib import Path
            self.owner.open_file(Path(selected["file"]))

    def open_report_folder(self):
        import subprocess
        subprocess.Popen(["open",str(self.reporter.out)])

    def update_licenses(self):
        result=self.matcher.suggest(limit=750)
        populate(self.matches,result,(
            "dealer_name","license_name","county","license_type",
            "score","decision","evidence"))
        summary=self.matcher.summary()
        self.license_status.setText(
            str(summary["linked"])+" reviewer-linked licenses  ·  "+
            str(summary["rejected"])+" rejected matches  ·  "+
            str(len(result))+" current suggestions")

    def open_license_source(self):
        row=self.selected_record(self.matches)
        if not row:return
        url=row.get("source_url","")
        if url.startswith(("https://","http://")):webbrowser.open(url)
        else:QMessageBox.warning(self,"No source URL","License evidence not available.")

    def approve_match(self):
        self.decide_match("linked")

    def reject_match(self):
        self.decide_match("rejected")

    def decide_match(self,decision):
        row=self.selected_record(self.matches)
        if not row:return
        if decision=="linked":
            reply=QMessageBox.question(
                self,"Confirm a documented license match",
                "Have you inspected the original license record, legal "
                "entity and retail address? This records a manual identity "
                "link, NOT guaranteed current license status.",
                QMessageBox.Yes|QMessageBox.No)
            if reply!=QMessageBox.Yes:return
        note,ok=QInputDialog.getText(
            self,"Document licensing review",
            "Explain your evidence and the reason for this decision:")
        if not ok or not note.strip():
            return
        try:
            self.matcher.decide(row["dealer_id"],row["license_id"],decision,note)
            self.update_licenses()
            self.owner.statusBar().showMessage(
                "Manual license match review saved with source provenance.",10000)
        except ValueError as exc:
            QMessageBox.warning(self,"Cannot record licensing review",str(exc))
