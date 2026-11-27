"""Noninteractive commands for repeatable runs and scripted workflows.

Examples:
    python cli.py discover --region 'Metro Orlando (4 counties)' --seed-csv seeds.csv
    python cli.py scan --max-dealers 5 --skip-recent-days 0
    python cli.py export
    python cli.py stats
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path

from core import COUNTY_GROUPS
from database import Repository
from pipeline import ResearchEngine, Settings


def parser():
    p = argparse.ArgumentParser(description='Central Florida new-car dealership staff research: public pages only')
    p.add_argument('--folder', type=Path, default=Path.home() / 'Documents' / 'CentralFLDealerResearch')
    sub = p.add_subparsers(dest='action', required=True)
    def options(cmd):
        cmd.add_argument('--region', default='Extended Central Florida (9 counties)', choices=list(COUNTY_GROUPS))
        cmd.add_argument('--seed-csv', default='')
        cmd.add_argument('--max-dealers', type=int, default=0)
        cmd.add_argument('--pages-per-dealer', type=int, default=18)
        cmd.add_argument('--delay', type=float, default=2.5)
        cmd.add_argument('--skip-recent-days', type=int, default=7)
        cmd.add_argument('--all-candidates', action='store_true', help='Do not filter out unbranded OSM candidates')
        cmd.add_argument('--search-dealers', action='store_true', help='Requires BRAVE_SEARCH_API_KEY')
        cmd.add_argument('--search-staff', action='store_true', help='Requires BRAVE_SEARCH_API_KEY')
        cmd.add_argument('--max-search-queries', type=int, default=28)
        cmd.add_argument('--javascript', action='store_true', help='Requires Playwright and Chromium')
    discover = sub.add_parser('discover', help='Import seeds and search OpenStreetMap, optionally Brave')
    options(discover)
    scan = sub.add_parser('scan', help='Scan public dealership staff pages from local database')
    options(scan)
    scan.add_argument('--dealer-id', action='append', default=[], help='Only scan given saved dealer ID; repeatable')
    both = sub.add_parser('all', help='Discover, then scan')
    options(both)
    sub.add_parser('export', help='Export local database as CSV and JSON reports')
    sub.add_parser('stats', help='Show stored coverage totals')
    suppress = sub.add_parser('suppress', help='Add an address to do-not-contact list')
    suppress.add_argument('email')
    suppress.add_argument('--reason', default='Manual request')
    unsuppress = sub.add_parser('unsuppress', help='Remove an email from local suppression list')
    unsuppress.add_argument('email')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    repo = Repository(args.folder)
    if args.action == 'export':
        for kind, value in repo.export().items():
            print(f'{kind}: {value}')
        return 0
    if args.action == 'stats':
        dealers, people, generic = repo.dealers(), repo.employees(), repo.contacts()
        print(f'Dealerships: {len(dealers)}; websites: {sum(bool(x.website) for x in dealers)}')
        print(f'Employees: {len(people)}; with published work emails: {sum(bool(x.email) for x in people)}')
        print(f'General/department inboxes: {len(generic)}; suppressed emails: {len(repo.suppressed())}')
        return 0
    if args.action == 'suppress':
        repo.suppress(args.email, args.reason)
        repo.export()
        print(f'Added suppression entry: {args.email}')
        return 0
    if args.action == 'unsuppress':
        repo.unsuppress(args.email)
        repo.export()
        print(f'Removed suppression entry: {args.email}')
        return 0
    settings = Settings(folder=repo.folder, region=args.region, seed_csv=args.seed_csv,
                        pages_per_dealer=args.pages_per_dealer, max_dealers=args.max_dealers,
                        seconds_between_pages=args.delay, only_franchise=not args.all_candidates,
                        skip_recent_days=args.skip_recent_days,
                        brave_key=os.environ.get('BRAVE_SEARCH_API_KEY', ''),
                        search_dealers=args.search_dealers, search_staff=args.search_staff,
                        max_search_queries=args.max_search_queries,
                        use_javascript=args.javascript,
                        selected_ids=tuple(getattr(args, 'dealer_id', [])))
    try:
        settings.validate()
    except ValueError as exc:
        print(f'Invalid settings: {exc}', file=sys.stderr)
        return 2
    engine = ResearchEngine(repo, threading.Event(), lambda kind, payload:
                            print(f'{kind}: {payload}') if kind in ('log', 'progress', 'total') else None)
    try:
        if args.action in ('discover', 'all'):
            engine.discover(settings)
        if args.action in ('scan', 'all'):
            engine.scan(settings)
    except KeyboardInterrupt:
        engine.stop.set()
        print('Interrupted; prior completed dealerships remain saved.')
        return 130
    except Exception as exc:
        print(f'Failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
