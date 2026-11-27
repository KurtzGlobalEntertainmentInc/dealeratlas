#!/usr/bin/env python3
"""Build a standalone Apple Silicon Dealer Atlas .app and an unsigned test DMG.

The DMG is NOT notarized or Developer-ID signed. For a public production
release, sign using a valid Developer ID Application identity and notarize.
"""
from __future__ import annotations
import argparse
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
RELEASE=HERE/"release"
VERSION="4.0.0"
APP_NAME="Dealer Atlas Professional"

def run(cmd,**kwargs):
    print("$ "+" ".join(map(str,cmd)),flush=True)
    return subprocess.run(list(map(str,cmd)),check=True,**kwargs)

def build(with_dmg=True):
    if sys.platform!="darwin":
        raise SystemExit("The standalone .app must be built on macOS.")
    icon=HERE/"assets"/"DealerAtlas.icns"
    if not icon.exists():
        raise SystemExit("Missing assets/DealerAtlas.icns. Run the icon setup first.")
    dist=RELEASE/"dist"
    builds=RELEASE/"build"
    dist.mkdir(parents=True,exist_ok=True)
    builds.mkdir(parents=True,exist_ok=True)
    hidden=(
      "inventory_service","inventory_crawl","new_inventory",
      "florida_discovery","vin_enrichment","contact_discovery",
      "pricing_validation","local_api","watch_intelligence",
      "license_reconciliation","research_reporting",
      "studio_research","studio_onboarding","demo_seed",
      "authorized_inventory_import"
    )
    command=[
        sys.executable,"-m","PyInstaller",
        "--clean","--noconfirm","--windowed","--onedir",
        "--name",APP_NAME,
        "--icon",str(icon),
        "--osx-bundle-identifier","com.dealeratlas.research",
        "--distpath",str(dist),"--workpath",str(builds),
        "--specpath",str(RELEASE),
    ]
    for module in hidden:
        command.extend(["--hidden-import",module])
    command.append(str(HERE/"studio_pro.py"))
    run(command,cwd=HERE)
    app=dist/(APP_NAME+".app")
    if not app.exists():
        raise RuntimeError("PyInstaller did not create the standalone .app.")
    plist=app/"Contents"/"Info.plist"
    with plist.open("rb") as file:
        info=plistlib.load(file)
    info.update({
        "CFBundleShortVersionString":VERSION,
        "CFBundleVersion":"400",
        "CFBundleDisplayName":APP_NAME,
        "CFBundleName":APP_NAME,
        "LSApplicationCategoryType":"public.app-category.business"
    })
    with plist.open("wb") as file:
        plistlib.dump(info,file)
    # A local ad-hoc signature binds the corrected version metadata to the
    # preview bundle. It is NOT a Developer ID signature or notarization.
    run(["codesign","--force","--deep","--sign","-",str(app)])
    run(["codesign","--verify","--deep",str(app)])
    executable=app/"Contents"/"MacOS"/APP_NAME
    if not executable.exists():
        raise RuntimeError("App bundle executable is missing.")
    # Require the bundled app to start with its own runtime, without project .venv.
    env=os.environ.copy()
    env["QT_QPA_PLATFORM"]="offscreen"
    env["DEALER_ATLAS_DEMO"]="1"
    result=subprocess.run([str(executable),"--demo","--self-test"],
                          cwd=str(RELEASE),env=env,
                          text=True,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,timeout=100)
    (RELEASE/"portable_selftest.log").write_text(result.stdout,encoding="utf-8")
    if result.returncode!=0 or "DEALER_ATLAS_SELF_TEST_PASS" not in result.stdout:
        raise RuntimeError("Standalone app self-test failed. Read portable_selftest.log.")
    print("Portable GUI self-test passed.",flush=True)
    dmg=None
    if with_dmg:
        with tempfile.TemporaryDirectory(prefix="dealeratlas-dmg-") as tmp:
            stage=Path(tmp)/"Dealer Atlas Professional"
            stage.mkdir(parents=True)
            shutil.copytree(app,stage/app.name,symlinks=True)
            (stage/"Applications").symlink_to("/Applications",target_is_directory=True)
            name=("DealerAtlasProfessional-"+VERSION+"-"+platform.machine()+
                  "-UNSIGNED-PREVIEW.dmg")
            dmg=RELEASE/name
            run(["hdiutil","create","-ov","-format","UDZO",
                 "-volname","Dealer Atlas Professional "+VERSION,
                 "-srcfolder",str(stage),str(dmg)])
            run(["hdiutil","imageinfo",str(dmg)],stdout=subprocess.DEVNULL)
    print("Standalone macOS app:",app,flush=True)
    if dmg:print("Unsigned preview DMG:",dmg,flush=True)
    print("IMPORTANT: This build is not signed with Developer ID or notarized.",
          flush=True)
    return app,dmg

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--no-dmg",action="store_true")
    args=parser.parse_args()
    build(with_dmg=not args.no_dmg)
