#!/usr/bin/env python3
"""Build a user-local Dealer Atlas macOS application launcher and icon."""
from pathlib import Path
import os
import plistlib
import subprocess
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QPen
from PySide6.QtCore import Qt, QRectF

HERE=Path(__file__).resolve().parent
HOME=Path.home()
DEST=HOME/"Applications"/"Dealer Atlas.app"
MACOS=DEST/"Contents"/"MacOS"
RES=DEST/"Contents"/"Resources"
MACOS.mkdir(parents=True,exist_ok=True)
RES.mkdir(parents=True,exist_ok=True)

app=QApplication([])
image=QImage(1024,1024,QImage.Format_ARGB32)
image.fill(Qt.transparent)
p=QPainter(image)
p.setRenderHint(QPainter.Antialiasing,True)
p.setRenderHint(QPainter.TextAntialiasing,True)
p.setPen(Qt.NoPen)
p.setBrush(QColor("#14263A"))
p.drawRoundedRect(QRectF(15,15,994,994),220,220)
p.setBrush(QColor("#BA2D39"))
p.drawRoundedRect(QRectF(150,192,42,618),15,15)
p.setPen(QPen(QColor("#FFFFFF")))
font=QFont("Helvetica Neue")
font.setPixelSize(410)
font.setWeight(QFont.Black)
p.setFont(font)
p.drawText(QRectF(210,230,750,500),Qt.AlignCenter,"DA")
font=QFont("Helvetica Neue")
font.setPixelSize(78)
font.setBold(True)
p.setFont(font)
p.setPen(QPen(QColor("#D1DAE2")))
p.drawText(QRectF(215,760,650,95),Qt.AlignCenter,"ATLAS")
p.end()
png=RES/"DealerAtlas.png"
image.save(str(png),"PNG")
app.quit()
iconset=HERE/"dealer_atlas.iconset"
iconset.mkdir(exist_ok=True)
sizes=[(16,1),(16,2),(32,1),(32,2),(128,1),(128,2),(256,1),(256,2),(512,1),(512,2)]
for base,scale in sizes:
    suffix="@2x" if scale==2 else ""
    path=iconset/("icon_"+str(base)+"x"+str(base)+suffix+".png")
    subprocess.run(["sips","-z",str(base*scale),str(base*scale),
                    str(png),"--out",str(path)],check=True,capture_output=True)
icon=RES/"DealerAtlas.icns"
subprocess.run(["iconutil","-c","icns",str(iconset),"-o",str(icon)],
               check=True,capture_output=True)
execfile=MACOS/"DealerAtlas"
execfile.write_text(
    "#!/bin/zsh\n"
    "cd "+str(HERE).replace(" ","\\ ")+"\n"
    "exec "+str(HERE/".venv"/"bin"/"python").replace(" ","\\ ")+
    " "+str(HERE/"studio_pro.py").replace(" ","\\ ")+" \"$@\"\n"
)
os.chmod(execfile,0o755)
info={
    "CFBundleName":"Dealer Atlas",
    "CFBundleDisplayName":"Dealer Atlas",
    "CFBundleIdentifier":"com.dealeratlas.research",
    "CFBundleExecutable":"DealerAtlas",
    "CFBundleIconFile":"DealerAtlas.icns",
    "CFBundlePackageType":"APPL",
    "CFBundleShortVersionString":"3.0.0",
    "CFBundleVersion":"300",
    "LSMinimumSystemVersion":"13.0",
    "NSHighResolutionCapable":True,
    "LSApplicationCategoryType":"public.app-category.business",
}
with (DEST/"Contents"/"Info.plist").open("wb") as f:
    plistlib.dump(info,f)
print("Application:",DEST)
print("Icon:",icon)
print("Executable:",execfile)
