#!/usr/bin/env python3
"""Inspect and import Florida state motor-vehicle dealer license snapshots.

The importer requires a local CSV and a provenance URL. It does NOT bypass
license-site access rules, download private data, or assert statewide completeness.
"""
import argparse
import json
from pathlib import Path
from florida_statewide import FloridaRegistry, FLORIDA_COUNTIES

def main(argv=None):
    p=argparse.ArgumentParser(description="Florida dealer license research importer")
    p.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    sub=p.add_subparsers(dest="action",required=True)
    load=sub.add_parser("import-csv",help="Import an FLHSMV-sourced CSV snapshot")
    load.add_argument("csv_file")
    load.add_argument("--source-url",required=True)
    load.add_argument("--source-date",default="")
    sub.add_parser("status",help="Show recorded license-source coverage")
    args=p.parse_args(argv)
    db=FloridaRegistry(args.folder)
    if args.action=="import-csv":
        result=db.import_csv(args.csv_file,args.source_url,args.source_date)
    else:
        result=db.summary()
    print(json.dumps(result,indent=2))
    return 0
if __name__=="__main__":
    raise SystemExit(main())
