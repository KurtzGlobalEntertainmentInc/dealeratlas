"""Dealer Atlas universal command search and workspace navigation.

Local-only. Search dealership records, publicly indexed vehicles and staff.
No network requests and no inferred email addresses are presented as confirmed.
"""
from __future__ import annotations
import re
from PySide6.QtCore import Qt, QTimer, QEvent, QSize
from PySide6.QtWidgets import (
    QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QListWidget,
    QListWidgetItem,QFrame,QPushButton
)


def folded(value):
    return re.sub(r"\s+"," ",str(value or "").casefold()).strip()


def make_index(window):
    items=[]
    for d in window.dealers:
        profile=next((x for x in window.profiles if x["dealer_id"]==d.id),{})
        label=(d.name or "")+"  ·  "+(d.city or "City not recorded")
        hay=" ".join(str(t or "") for t in (
            d.name,d.city,d.brand,d.website,d.address,
            profile.get("phone"),profile.get("sales_phone"),
            profile.get("group_name")))
        items.append({
            "kind":"dealer","id":d.id,"title":label,
            "detail":"DEALERSHIP  •  "+(d.brand or "Brand pending review"),
            "search":folded(hay)})
    for row in window.cars:
        kind=str(row.get("condition") or "").upper()
        label=" ".join(str(row.get(t) or "") for t in ("year","make","model","trim")).strip()
        price=row.get("price")
        formatted=("$"+format(price,",") if isinstance(price,int) else "Price not published")
        items.append({
            "kind":"car","id":row["id"],
            "title":label,
            "detail":kind+"  •  "+row.get("dealership","")+"  •  "+formatted,
            "search":folded(" ".join(str(row.get(k) or "") for k in (
                "year","make","model","trim","vin","stock","dealership","city",
                "price","fuel","condition","exterior_color"))),
            "dealer_id":row["dealer_id"],
        })
    for p in window.people:
        items.append({
            "kind":"person","id":p.dealer_id,
            "name":p.name,"title":p.name+"  ·  "+p.title,
            "detail":"STAFF  •  "+p.dealership+
                     ("  •  Public work email" if p.email else ""),
            "search":folded(" ".join(str(x or "") for x in (
                p.name,p.title,p.dealership,p.email))),
        })
    for e in window.executives:
        items.append({
            "kind":"executive","id":e.get("group_name",""),
            "name":e.get("name",""),
            "title":e.get("name","")+"  ·  "+e.get("title",""),
            "detail":"DEALER GROUP LEADERSHIP  •  "+e.get("group_name",""),
            "search":folded(" ".join(str(e.get(k) or "") for k in (
                "name","title","group_name","work_email"))),
        })
    return items


class CommandSearch(QDialog):
    def __init__(self,window):
        super().__init__(window)
        self.parent_window=window
        self.index=make_index(window)
        self.setWindowTitle("Search Dealer Atlas")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumSize(730,540)
        self.resize(790,615)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(22,22,22,18)
        outer.setSpacing(11)
        heading=QLabel("Search your dealership intelligence")
        heading.setObjectName("heading")
        outer.addWidget(heading)
        explainer=QLabel(
            "Find a dealership, vehicle, VIN, stock number, employee or dealer-group executive.")
        explainer.setObjectName("muted")
        outer.addWidget(explainer)
        self.query=QLineEdit()
        self.query.setPlaceholderText("Search across the local research database…")
        self.query.setMinimumHeight(45)
        outer.addWidget(self.query)
        self.found=QLabel("")
        self.found.setObjectName("muted")
        outer.addWidget(self.found)
        self.results=QListWidget()
        self.results.setSpacing(1)
        outer.addWidget(self.results,1)
        foot=QHBoxLayout()
        tip=QLabel("↑ / ↓  Navigate     ↵  Open result     Esc  Close")
        tip.setObjectName("muted")
        foot.addWidget(tip,1)
        close=QPushButton("CLOSE")
        close.setObjectName("secondary")
        close.clicked.connect(self.reject)
        foot.addWidget(close)
        outer.addLayout(foot)
        self.refresh_timer=QTimer(self)
        self.refresh_timer.setSingleShot(True)
        self.refresh_timer.setInterval(90)
        self.refresh_timer.timeout.connect(self.refresh)
        self.query.textChanged.connect(lambda _:
            self.refresh_timer.start())
        self.query.returnPressed.connect(self.activate)
        self.query.installEventFilter(self)
        self.results.itemDoubleClicked.connect(lambda *_:self.activate())
        self.results.itemActivated.connect(lambda *_:self.activate())
        self.query.setFocus()
        self.refresh()

    def eventFilter(self,obj,event):
        if obj is self.query and event.type()==QEvent.Type.KeyPress:
            if event.key()==Qt.Key_Down:
                index=self.results.currentRow()+1
                self.results.setCurrentRow(min(index,self.results.count()-1))
                return True
            if event.key()==Qt.Key_Up:
                self.results.setCurrentRow(max(0,self.results.currentRow()-1))
                return True
        return super().eventFilter(obj,event)

    def refresh(self):
        q=folded(self.query.text())
        self.results.clear()
        if not q:
            self.found.setText("Type at least two characters to search. Press ⌘K anywhere in Dealer Atlas.")
            return
        if len(q)<2:
            self.found.setText("Enter another character to narrow your search.")
            return
        terms=q.split()
        ranked=[]
        for record in self.index:
            s=record["search"]
            if not all(term in s for term in terms):
                continue
            title=folded(record["title"])
            exact_bonus=0 if s==q else 1 if title.startswith(q) else 2 if q in title else 3
            priority={"dealer":0,"car":1,"person":2,"executive":3}[record["kind"]]
            ranked.append((exact_bonus,priority,len(s),record))
        ranked.sort(key=lambda r:(r[0],r[1],r[2]))
        for _,_,_,record in ranked[:75]:
            item=QListWidgetItem(record["title"]+"\n"+record["detail"])
            item.setData(Qt.UserRole,record)
            item.setSizeHint(QSize(10,55))
            self.results.addItem(item)
        count=len(ranked)
        self.found.setText(str(count)+" matches"+(
            "  •  showing first 75 (refine search for more)" if count>75 else ""
        ))
        if self.results.count():
            self.results.setCurrentRow(0)

    def activate(self):
        item=self.results.currentItem()
        if item is None:
            return
        data=item.data(Qt.UserRole)
        self.accept()
        self.parent_window.open_search_result(data)
