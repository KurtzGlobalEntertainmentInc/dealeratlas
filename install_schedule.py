#!/usr/bin/env python3
"""Configure macOS launchd inventory refreshes at 8 AM, 2 PM, 8 PM local time."""
import plistlib
from pathlib import Path
import os
import subprocess
import sys

HOME=Path.home()
LABEL="com.dealeratlas.inventory-refresh"
AGENT=HOME/"Library"/"LaunchAgents"/(LABEL+".plist")
ROOT=HOME/"Documents"/"CentralFLDealerResearch"
HERE=Path(__file__).resolve().parent
PYTHON=HERE/".venv"/"bin"/"python"
if not PYTHON.exists():
    PYTHON=Path(sys.executable)
AGENT.parent.mkdir(parents=True,exist_ok=True)
ROOT.mkdir(parents=True,exist_ok=True)
settings={
    "Label":LABEL,
    "ProgramArguments":[str(PYTHON),"-u",str(HERE/"inventory_service.py"),
                        "--mode","scheduled"],
    "WorkingDirectory":str(HERE),
    "StartCalendarInterval":[
        {"Hour":8,"Minute":0},
        {"Hour":14,"Minute":0},
        {"Hour":20,"Minute":0},
    ],
    "StandardOutPath":str(ROOT/"inventory_launchd.log"),
    "StandardErrorPath":str(ROOT/"inventory_launchd_error.log"),
    "RunAtLoad":False,
    "ProcessType":"Background",
}
with AGENT.open("wb") as handle:
    plistlib.dump(settings,handle)
os.chmod(AGENT,0o644)
uid=os.getuid()
domain="gui/"+str(uid)
subprocess.run(["launchctl","bootout",domain+"/"+LABEL],
               check=False,capture_output=True)
r=subprocess.run(["launchctl","bootstrap",domain,str(AGENT)],
                 capture_output=True,text=True)
if r.returncode!=0:
    raise SystemExit("Failed to register launchd job: "+(r.stderr or r.stdout))
result=subprocess.run(["launchctl","print",domain+"/"+LABEL],
                      capture_output=True,text=True)
print("launchd schedule:",str(AGENT))
print("Configured at local times: 08:00, 14:00, 20:00")
print("Job registered:",result.returncode==0)
if result.returncode!=0:
    print(result.stderr[:600])
