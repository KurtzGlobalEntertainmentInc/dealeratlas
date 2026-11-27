"""Worker-side orchestration. Never touches Tkinter widgets."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import threading

from core import (COUNTY_GROUPS, Dealer, PoliteFetcher, create_session,
                  discover_osm, load_seeds, scan_dealer)
from database import Repository
from search_sources import discover_search
from browser_renderer import BrowserRenderer


@dataclass
class Settings:
    folder: Path
    region: str = 'Extended Central Florida (9 counties)'
    seed_csv: str = ''
    pages_per_dealer: int = 18
    max_dealers: int = 0
    seconds_between_pages: float = 2.5
    only_franchise: bool = True
    skip_recent_days: int = 7
    brave_key: str = ''
    search_dealers: bool = False
    search_staff: bool = False
    max_search_queries: int = 28
    use_javascript: bool = False
    selected_ids: tuple[str, ...] = field(default_factory=tuple)

    def validate(self):
        if self.region not in COUNTY_GROUPS:
            raise ValueError('Choose a known region')
        if self.seed_csv and not Path(self.seed_csv).expanduser().is_file():
            raise ValueError('Seed CSV does not exist')
        if not 2 <= self.pages_per_dealer <= 100:
            raise ValueError('Pages per dealer must be 2–100')
        if not 0 <= self.max_dealers <= 10000:
            raise ValueError('Max dealers must be 0–10000')
        if not 2 <= self.seconds_between_pages <= 90:
            raise ValueError('Delay must be 2–90 seconds')
        if not 0 <= self.skip_recent_days <= 365:
            raise ValueError('Recent-scan threshold must be 0–365 days')
        if not 0 <= self.max_search_queries <= 300:
            raise ValueError('Search query budget must be 0–300')
        if (self.search_dealers or self.search_staff) and not self.brave_key.strip():
            raise ValueError('Brave Search enabled but API key is empty')


class ResearchEngine:
    def __init__(self, repo: Repository, stop: threading.Event, notify):
        self.repo = repo
        self.stop = stop
        self.notify = notify  # (kind, payload)

    def info(self, text: str, level: str = 'INFO'):
        self.repo.log(level, text)
        self.notify('log', f'{level}: {text}')

    def discover(self, settings: Settings):
        settings.validate()
        run = self.repo.start_run('discovery')
        result = 'complete'
        try:
            incoming = []
            if settings.seed_csv:
                seeds = load_seeds(str(Path(settings.seed_csv).expanduser()))
                incoming.extend(seeds)
                self.info(f'Imported {len(seeds)} dealership seed rows')
            counties = COUNTY_GROUPS[settings.region]
            with create_session() as session:
                if counties and not self.stop.is_set():
                    incoming.extend(discover_osm(counties, session, self.stop, self.info))
                if (counties and settings.search_dealers and not self.stop.is_set()):
                    incoming.extend(discover_search(counties, settings.brave_key,
                        settings.max_search_queries, session, self.stop, self.info))
            # Keep independently named dealers even if they share an auto-group domain.
            from core import merge_dealers
            incoming = merge_dealers(incoming)
            count = self.repo.upsert_dealers(incoming)
            if self.stop.is_set():
                result = 'stopped'
            self.info(f'Discovery {result}: processed {count} candidate dealership records; review franchise and location status.')
            self.repo.export()
            self.notify('reload', None)
            return count
        except Exception as exc:
            result = 'error'
            self.info(f'Discovery failed: {exc}', 'ERROR')
            raise
        finally:
            self.repo.finish_run(run, result)

    def _is_recent(self, dealer: Dealer, max_days: int) -> bool:
        if not max_days or not dealer.last_scanned or dealer.scan_status != 'scanned':
            return False
        try:
            then = datetime.fromisoformat(dealer.last_scanned)
            elapsed = datetime.now(timezone.utc) - then
            return elapsed.total_seconds() < max_days * 86400
        except (TypeError, ValueError):
            return False

    def scan(self, settings: Settings) -> int:
        settings.validate()
        dealers = self.repo.dealers()
        if settings.selected_ids:
            dealer_ids = set(settings.selected_ids)
            dealers = [d for d in dealers if d.id in dealer_ids]
        dealers = [d for d in dealers if d.website and not d.exclude and
                   d.discovery_status != 'excluded: not new-car' and
                   (not settings.only_franchise or d.review_status == 'confirmed new-car'
                    or d.discovery_status in ('confirmed new-car dealer', 'confirmed by supplied seed',
                    'franchised-brand candidate: verify', 'search-index franchise candidate: verify',
                    'new inventory linked on website: verify')) and
                   not self._is_recent(d, settings.skip_recent_days)]
        if settings.max_dealers:
            dealers = dealers[:settings.max_dealers]
        self.notify('total', len(dealers))
        if not dealers:
            self.info('No eligible dealers. Check the new-car candidate filter, recent-scan threshold and website entries.')
            return 0
        run = self.repo.start_run('staff scan')
        complete = 0
        result = 'complete'
        try:
            with create_session() as session:
                fetcher = PoliteFetcher(session, self.stop, settings.seconds_between_pages, self.info)
                if settings.use_javascript:
                    try:
                        manager = BrowserRenderer(self.info)
                        manager.__enter__()
                        renderer = manager
                    except RuntimeError as exc:
                        self.info(f'Optional JavaScript renderer disabled: {exc}', 'WARN')
                        manager = None
                        renderer = None
                else:
                    manager = None
                    renderer = None
                try:
                    for index, dealer in enumerate(dealers, 1):
                        if self.stop.is_set():
                            break
                        self.info(f'[{index}/{len(dealers)}] {dealer.name} — {dealer.website}')
                        audit = []
                        found, general = scan_dealer(dealer, fetcher, session,
                            settings.pages_per_dealer,
                            settings.brave_key if settings.search_staff else '', self.info,
                            page_event=lambda url, status, count: audit.append((url, status, count)),
                            renderer=renderer)
                        if self.stop.is_set():
                            # Do not replace an older complete scan with a partially stopped result.
                            self.info('Interrupted scan: preserving previously stored results for this dealer.')
                            break
                        # An inaccessible page or temporarily empty staff template
                        # must not destroy a prior successful employee directory.
                        prior = self.repo.employees(dealer.id)
                        if not found and prior:
                            older = self.repo.dealer(dealer.id)
                            if older:
                                dealer.employees_found = older.employees_found
                                dealer.direct_emails_found = older.direct_emails_found
                                dealer.last_scanned = older.last_scanned
                            dealer.scan_status = 'no staff verified; earlier records retained for review'
                            self.repo.update_dealer(dealer)
                            self.info('No staff verified in current pass; preserving previously '
                                      'published records pending source review.', 'WARN')
                        else:
                            self.repo.replace_scan(dealer, found, general, audit)
                        complete += 1
                        self.info(f'Found {len(found)} staff, {dealer.direct_emails_found} published individual emails, '
                                  f'{len(general)} department/general inboxes, {dealer.pages_scanned} HTML pages')
                        self.notify('progress', (complete, len(dealers)))
                        self.notify('reload', None)
                finally:
                    if manager is not None:
                        manager.__exit__(None, None, None)
            if self.stop.is_set():
                result = 'stopped'
            self.info(f'Scan {result}: {complete} of {len(dealers)} dealers completed and saved.')
            self.repo.export()
            self.notify('reload', None)
            return complete
        except Exception as exc:
            result = 'error'
            self.info(f'Scan failed: {exc}', 'ERROR')
            raise
        finally:
            self.repo.finish_run(run, result, f'{complete}/{len(dealers)} dealerships scanned')

    def export(self):
        files = self.repo.export()
        self.info(f'Exported {len(files)} files to {self.repo.folder}')
        self.notify('reload', None)
        return files
