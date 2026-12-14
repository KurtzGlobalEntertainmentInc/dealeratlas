"""Run genuine UI checks on available iPhone and iPad simulators."""
import json
import pathlib
import subprocess

evidence = pathlib.Path("TestEvidence")
evidence.mkdir(exist_ok=True)
devices = json.loads(subprocess.check_output(["xcrun","simctl","list","devices","available","-j"]))["devices"]
candidates = []
for runtime, rows in devices.items():
    if ".iOS-" in runtime:
        version = tuple(int(v) for v in runtime.split(".iOS-")[-1].split("-"))
        if version >= (26,):
            candidates.extend((version, row) for row in rows if row.get("isAvailable"))
for label, prefix, preferred in [("iphone","iPhone","Pro Max"),("ipad","iPad","13-inch")]:
    pool = [(ver,d) for ver,d in candidates if d["name"].startswith(prefix)]
    if not pool:
        raise SystemExit("No supported "+label+" simulator")
    ver, device = max(pool, key=lambda v:(v[0],preferred in v[1]["name"]))
    udid=device["udid"]
    print("Testing", label, device["name"], udid, flush=True)
    subprocess.run(["xcodebuild","-project","DealerAtlas.xcodeproj","-scheme","DealerAtlas",
                    "-destination","platform=iOS Simulator,id="+udid,
                    "-parallel-testing-enabled","NO","-resultBundlePath",str(evidence/(label+".xcresult")),
                    "CODE_SIGNING_ALLOWED=NO","test"],check=True)
