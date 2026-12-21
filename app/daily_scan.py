"""Scheduled discovery of new magazine issues. This module never queues PDFs."""
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LOG = logging.getLogger(__name__)
EASTERN = ZoneInfo('America/New_York')
from catalog_feed import KIND_V2 as LOCAL_INDEX_KIND

SETTING = 'daily_publisher_scan_v1'
SLOT_HOURS = (3, 9, 15, 21)
CADENCE = 'six_hour_eastern_v1'
ACTIVE_URLS = frozenset([
  "https://www.mira.org/newsletr/archive.htm",
  "https://www.cladglobal.com/CLADmag-architecture-design-magazine",

  "https://emergency.lacity.gov/newsletters",
  "https://civil-protection-knowledge-network.europa.eu/ucpkn-newsletter/archive-ucpkn-newsletters",
  "https://newsletters.wpamushroomclub.org/newsletters",
  "https://www.albertamushrooms.ca/spore-print/",
  "https://gf.nd.gov/magazine/archive",
  "https://www.wildlifedepartment.com/outdoorok/magazine/outdoor-oklahoma-magazine-archive",
  "https://www.wetherbyclassiccarclub.org.uk/club.magazines.html",
  "https://www.designing-electronics.com/latest-issues/",
  "https://www.mikroelektronik.fraunhofer.de/en/Presse/NachrichtenUebersicht/nachrichten-download.html",
  "https://hub-4.com/magazines",
  "https://engineeringsubcontractor.com/magazine/",
  "https://www.mountain.rescue.org.uk/back_issues/",
  "https://www.solarcookers.org/newsletters/",
  "https://lancaster.unl.edu/nebline/archive/",
  "https://marbleseed.org/news/organic-broadcaster",
  "https://montgomerycountywoodturners.org/newsletters/",
  "https://magazine.raspberrypi.com/issues",
  "https://spinoff.nasa.gov/spinoff/archives",
  "https://www.raspberrypi.org/hello-world/issues",
  "https://fullcirclemagazine.org/magazines/",
  "https://www.pclosmag.com/pdf.html",
  "https://freebsdfoundation.org/our-work/journal/browser-based-edition/",
  "https://cerncourier.com/p/magazine/",
  "https://engineering.lehigh.edu/research/resolve",
  "https://magazine.texasarchitects.org/issue/",
  "https://swuhealth.gov/magazine/",
  "https://dol.nebraska.gov/trends",
  "https://www.fws.gov/library/collections/fish-wildlife-news",
  "https://thewildflowersociety.org.uk/wfs-magazines-past-issues/",
  "https://www.wipo.int/en/web/wipo-magazine/archive",
  "https://www.faa.gov/newsroom/safety-briefing/archived-faa-safety-briefing-magazine-issues",
  "https://messenger.eso.org/",
  "https://www.richmondfed.org/publications/research/econ_focus/archive",
  "https://www.loc.gov/lcm/",
  "https://magazine.uncg.edu/past-issues/",
  "https://www.slu.edu/universitas/archive/index.php",
  "https://magazine.ucsf.edu/archive",
  "https://magazine.medlineplus.gov/issues/past-issues",
  "https://www.morrisarboretum.org/learn-discover/seasons-magazine",
  "https://conservation.ca.gov/cgs/publications/cg-magazine",
  "https://www.pct.edu/magazine/past-issues",
  "https://www.keckmedicine.org/magazine/usc-health-past-issues/",
  "https://environment.yale.edu/canopy/issues",
  "https://www.cactusandsucculentreview.org.uk/low-res-downloads.html",
  "https://www.retromagazine.net/category/retromagazine-world/numeri-in-inglese/",
  "https://mdc.mo.gov/magazines/missouri-conservationist",
  "https://gesneriadsociety.org/current-gleanings/",
  "https://www.nparks.gov.sg/sbg/research/publications/gardenwise",
  "https://engineering.dartmouth.edu/magazine/archives",
  "https://pagedout.institute/?page=issues.php",
  "https://www.andrews.edu/focus/index.html",
  "https://onwisconsinoutdoors.com/back-issues/",
  "https://www.uvic.ca/alumni/read-and-explore/explore-the-archive/index.php",
  "https://wcponline.com/digital-archive/",
  "https://acfchefs.org/ACF/Media2/Publications2/NCR2/NCRArchives2/ACF/About/Media/Publications/NCR/Archives/",
  "https://www.niir.org/entrepreneur-india-magazine",
  "https://asrs.arc.nasa.gov/publications/callback.html",
  "https://www.cccu.org/archived-issues/",
  "https://xerces.org/wings",
  "https://codelift-managed.xray-mag.com/Magazines",
  "https://www.irregular-magazine.com/back-issues/",
  "https://naturealberta.ca/magazine/",
  "https://kdl.org/kaleidoscope/",
  "https://mmrmag.com/magazine.php",
  "https://www.gowpf.org/together",
  "https://www.setonmagazine.com/download-pdf-issues",
  "https://i4is.org/publications/principium/",
  "https://www.obsmag.org/issues/published/"
])
EXCLUDED_KINDS = {'direct', 'pdfmagaz', 'freemagazinespdf', 'public_archive', 'modernist', 'archive_metadata_only'}
BUSY = ('Scanning', 'Queued')

def slots(now):
    local = now.astimezone(EASTERN)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    today = [midnight.replace(hour=h) for h in SLOT_HOURS]
    due = max((slot for slot in today if slot <= local), default=(midnight-timedelta(days=1)).replace(hour=SLOT_HOURS[-1]))
    following = min((slot for slot in today if slot > local), default=(midnight+timedelta(days=1)).replace(hour=SLOT_HOURS[0]))
    return due, following

def window_key(slot):
    # UTC keys compare in order across restarts and daylight-saving changes.
    return slot.astimezone(timezone.utc).isoformat()

class DailyScan:
    def __init__(self, sql, mutex, scan, active_urls=ACTIVE_URLS, now=None, after_scan=None, ready=None, blocked_ids=None):
        self.sql = sql
        self.lock = mutex
        self.scan = scan
        self.after_scan = after_scan
        self.ready = ready or (lambda: True)
        self.blocked_ids = blocked_ids or (lambda: ())
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.active_urls = frozenset(active_urls)
        self.enabled = os.environ.get('MDM_DAILY_SCAN', 'on').lower() not in {'off', 'no', 'false', '0'}
        self.stop = threading.Event()
        self.thread = None
        self.running = False

    def _read(self):
        row = self.sql('SELECT value FROM settings WHERE key=?', (SETTING,), True)
        return json.loads(row['value']) if row else None

    def _write(self, value):
        self.sql('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', (SETTING, json.dumps(value)))

    def _can_scan(self,row):
        return row['kind']==LOCAL_INDEX_KIND or (row['url'] in self.active_urls and row['kind'] not in EXCLUDED_KINDS)

    def _eligible(self):
        blocked = set(self.blocked_ids())
        return [r for r in self.sql('SELECT id,url,kind,status,last_scan FROM sources WHERE enabled=1 ORDER BY id DESC')
                if r['id'] not in blocked and self._can_scan(r)]

    def eligible_source_ids(self,include_local=True):
        return frozenset(row['id'] for row in self._eligible() if include_local or row['kind']!=LOCAL_INDEX_KIND)

    def _initialize(self):
        record = self._read() or {}
        if record.get('cadence') != CADENCE:
            # Fresh installs and cadence changes start at the next scheduled slot.
            # Preserve historical attempts, completion times, and result counts.
            due, _ = slots(self.now())
            if 'last_window' in record:
                record['previous_daily_window'] = record.pop('last_window')
            record.update(cadence=CADENCE, enrolled_after=window_key(due))
            self._write(record)

    def status(self):
        due, following = slots(self.now())
        with self.lock:
            record = self._read() or {}
            done = max(record.get('enrolled_after', ''), record.get('last_window', ''))
            next_run = due if record.get('cadence') == CADENCE and window_key(due) > done else following
            return {
                'enabled': self.enabled,
                'running': self.running,
                'time_zone': str(EASTERN),
                'interval_hours': 6,
                'slot_hours': SLOT_HOURS,
                'next_at': next_run.isoformat() if self.enabled else None,
                'eligible_sources': len(self._eligible()),
                'completed_at': record.get('last_completed'),
                'recent_completed_slots': record.get('recent_completed_slots', []),
                'last_attempted': record.get('last_attempted'),
                'last_sources_checked': record.get('last_sources_checked'),
                'last_sources_failed': record.get('last_sources_failed'),
                'last_callback_errors': record.get('last_callback_errors'),
            }

    def run_due(self):
        if not self.enabled:
            return False
        due, _ = slots(self.now())
        window = window_key(due)
        due_utc = due.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        with self.lock:
            self._initialize()
            if not self.ready():
                return False
            record = self._read()
            if self.running or window <= max(record.get('enrolled_after', ''), record.get('last_window', '')):
                return False
            if self.sql("SELECT 1 FROM sources WHERE status IN (?,?) LIMIT 1", BUSY, True):
                return False
            self.running = True
            try:
                record['last_attempted'] = self.now().isoformat()
                self._write(record)
            except Exception:
                self.running = False
                raise
        try:
            eligible = self._eligible()
            checked = failed = callback_errors = 0
            for item in eligible:
                if self.stop.is_set():
                    return False
                sid = item['id']
                with self.lock:
                    # Re-check immediately: a source can have been edited or removed.
                    row = self.sql('SELECT id,url,kind,status,last_scan FROM sources WHERE id=? AND enabled=1', (sid,), True)
                    if not row or not self._can_scan(row):
                        continue
                    # A manual scan or previous app process already attempted this one in this window.
                    if (row['last_scan'] or '') >= due_utc:
                        continue
                    if row['status'] in BUSY:
                        return False
                    before = None
                    if self.after_scan is not None and row['kind']!=LOCAL_INDEX_KIND:
                        before = self.sql('SELECT coalesce(max(id),0) AS id FROM issues', one=True)['id']
                    self.sql('UPDATE sources SET status=? WHERE id=?', ('Scanning', sid))
                self.scan(sid)
                checked += 1
                result = self.sql('SELECT status FROM sources WHERE id=?', (sid,), True)
                success = bool(result and result['status'].endswith(' PDF links found'))
                failed += int(not success)
                if success and before is not None:
                    issue_ids = [r['id'] for r in self.sql(
                        'SELECT id FROM issues WHERE source_id=? AND id>? ORDER BY id', (sid,before))]
                    if issue_ids:
                        try:
                            self.after_scan(sid,issue_ids)
                        except Exception:
                            callback_errors += 1
                            LOG.exception('Optional post-scan handler failed for source %s',sid)
                if self.stop.wait(0.35):
                    return False
            with self.lock:
                record.update(last_window=window, last_completed=self.now().isoformat(),
                              last_sources_checked=checked, last_sources_failed=failed, last_callback_errors=callback_errors)
                history = record.get('recent_completed_slots', [])
                record['recent_completed_slots'] = (history + [{'window': window, 'completed_at': record['last_completed'],
                    'sources_checked': checked, 'sources_failed': failed, 'callback_errors': callback_errors}])[-8:]
                self._write(record)
            return True
        finally:
            with self.lock:
                self.running = False

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.run_due()
            except Exception:
                LOG.exception('Daily publisher scan did not finish; will retry')
            self.stop.wait(60)

    def start(self):
        if not self.enabled or (self.thread and self.thread.is_alive()):
            return
        self.stop.clear()
        with self.lock:
            self._initialize()
        self.thread = threading.Thread(target=self._loop, name='rdm-scheduled-publisher-scan', daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
