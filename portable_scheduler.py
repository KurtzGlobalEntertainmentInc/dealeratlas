"""Opt-in local macOS three-times-daily inventory schedule.

No background cloud services; launchd only runs when the user's Mac session is
available. Installing updates the previous Dealer Atlas inventory LaunchAgent
after retaining a backup of its prior plist.
"""
from __future__ import annotations
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL="com.dealeratlas.inventory-refresh"
HOURS=(8,14,20)

def agent_path():
    return Path.home()/"Library"/"LaunchAgents"/(LABEL+".plist")

def build_plist(executable,folder,frozen=True,source_script=""):
    exe=Path(executable).expanduser().resolve()
    root=Path(folder).expanduser().resolve()
    if not exe.exists():
        raise ValueError("The application executable is missing.")
    if frozen:
        if ".app/Contents/MacOS/" not in str(exe):
            raise ValueError("Choose a bundled Dealer Atlas macOS application.")
        args=[str(exe),"--worker","inventory_service","--mode","scheduled"]
    else:
        script=Path(source_script).expanduser().resolve()
        if not script.exists() or script.name!="inventory_service.py":
            raise ValueError("The inventory service source script is missing.")
        args=[str(exe),str(script),"--mode","scheduled"]
    return {
       "Label":LABEL,
       "ProgramArguments":args,
       "EnvironmentVariables":{
           "DEALER_ATLAS_DATA_DIR":str(root)
       },
       "StartCalendarInterval":[{"Hour":n,"Minute":0} for n in HOURS],
       "RunAtLoad":False,
       "KeepAlive":False,
       "StandardOutPath":str(root/"inventory_launchd.log"),
       "StandardErrorPath":str(root/"inventory_launchd_error.log"),
       "WorkingDirectory":str(root),
    }

def installed():
    target=agent_path()
    if not target.exists():return False
    try:
        record=plistlib.loads(target.read_bytes())
        return record.get("Label")==LABEL
    except (ValueError,TypeError,EOFError):
        return False

def install(executable,folder,frozen=True,source_script=""):
    if sys.platform!="darwin":
        raise RuntimeError("macOS launchd is required.")
    root=Path(folder).expanduser().resolve()
    root.mkdir(parents=True,exist_ok=True)
    content=build_plist(executable,root,frozen,source_script)
    target=agent_path()
    target.parent.mkdir(parents=True,exist_ok=True)
    old=target.read_bytes() if target.exists() else None
    backup=target.with_name(target.name+".previous")
    if old is not None:
        backup.write_bytes(old)
    domain="gui/"+str(os.getuid())
    subprocess.run(["launchctl","bootout",domain+"/"+LABEL],
                   capture_output=True,text=True,check=False)
    temporary=target.with_suffix(".new")
    temporary.write_bytes(plistlib.dumps(content))
    temporary.replace(target)
    try:
        process=subprocess.run(
            ["launchctl","bootstrap",domain,str(target)],
            capture_output=True,text=True)
        if process.returncode!=0:
            raise RuntimeError(process.stderr.strip() or "launchctl bootstrap failed")
    except Exception:
        if old is not None:
            target.write_bytes(old)
            subprocess.run(["launchctl","bootstrap",domain,str(target)],
                           capture_output=True,check=False)
        else:
            target.unlink(missing_ok=True)
        raise
    return target

def disable():
    if sys.platform!="darwin":
        raise RuntimeError("macOS launchd is required.")
    target=agent_path()
    domain="gui/"+str(os.getuid())
    subprocess.run(["launchctl","bootout",domain+"/"+LABEL],
                   capture_output=True,check=False)
    if target.exists():
        target.unlink()
    return True
