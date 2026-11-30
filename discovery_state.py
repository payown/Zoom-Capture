"""Durable discovery checkpoints, provider inventory and per-run file outcomes."""

from datetime import date, timedelta


def windows(first, last):
    while first <= last:
        end = min(first + timedelta(days=27), last)
        yield first, end
        first = end + timedelta(days=1)


class DiscoveryState:
    def __init__(self, ledger):
        self.ledger = ledger
        with ledger.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS discovery_hosts(account TEXT,host TEXT,through_day TEXT,
                    sweep_day TEXT, PRIMARY KEY(account,host));
                CREATE TABLE IF NOT EXISTS discovery_alias(account TEXT,selector TEXT,canonical TEXT,
                    PRIMARY KEY(account,selector,canonical));
                CREATE TABLE IF NOT EXISTS provider_files(account TEXT,host TEXT,meeting TEXT,file TEXT,
                    meeting_day TEXT,segment_day TEXT,status TEXT,error TEXT,attempts INTEGER,
                    retry_at REAL,job_id TEXT,PRIMARY KEY(account,host,meeting,file));
                CREATE TABLE IF NOT EXISTS run_files(job_id TEXT,account TEXT,host TEXT,meeting TEXT,
                    file TEXT,outcome TEXT,PRIMARY KEY(job_id,account,host,meeting,file));
                CREATE TABLE IF NOT EXISTS zoom_cooldown(account TEXT PRIMARY KEY,until_ts REAL);
                CREATE TABLE IF NOT EXISTS retry_dispatch(account TEXT PRIMARY KEY,not_before REAL);
            """)

    def plan(self, account, selector, today, overlap, horizon, target, history):
        floor = today - timedelta(days=horizon - 1)
        if target:
            return [(target, target, "manual")]
        if history:
            return [(a, b, "history") for a, b in windows(floor, today)]
        recent = today - timedelta(days=overlap - 1)
        with self.ledger.connection() as db:
            db.execute(
                "INSERT OR IGNORE INTO discovery_hosts VALUES (?,?,?,?)",
                (account, selector, (recent - timedelta(days=1)).isoformat(), floor.isoformat()),
            )
            row = db.execute(
                "SELECT through_day,sweep_day FROM discovery_hosts WHERE account=? AND host=?",
                (account, selector),
            ).fetchone()
        # Retain the missed interval regardless of its age. Only the rotating historical scan is bounded.
        start = min(recent, date.fromisoformat(row[0]) + timedelta(days=1))
        planned = [(a, b, "forward") for a, b in windows(start, today)]
        sweep = max(floor, date.fromisoformat(row[1]))
        if sweep >= start:
            sweep = floor
        if sweep < start:
            planned.append(
                (sweep, min(start - timedelta(days=1), sweep + timedelta(days=27)), "sweep")
            )
        return planned

    def checkpoint(self, account, selector, kind, end):
        with self.ledger.connection() as db:
            if kind == "forward":
                db.execute(
                    "UPDATE discovery_hosts SET through_day=MAX(through_day,?) WHERE account=? AND host=?",
                    (str(end), account, selector),
                )
            elif kind == "sweep":
                db.execute(
                    "UPDATE discovery_hosts SET sweep_day=? WHERE account=? AND host=?",
                    (str(end + timedelta(days=1)), account, selector),
                )

    def known_hosts(self, account, selector):
        with self.ledger.connection() as db:
            return {
                r[0]
                for r in db.execute(
                    "SELECT canonical FROM discovery_alias WHERE account=? AND selector=? ORDER BY rowid DESC LIMIT 1",
                    (account, selector),
                )
            } | {selector}

    def remember_host(self, account, selector, canonical):
        with self.ledger.connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO discovery_alias VALUES(?,?,?)",
                (account, selector, canonical),
            )

    def discovered(self, identity, meeting_day, segment_day, job_id):
        with self.ledger.connection() as db:
            db.execute(
                """INSERT INTO provider_files VALUES(?,?,?,?,?,?,'ready',NULL,0,0,?)
                ON CONFLICT(account,host,meeting,file) DO UPDATE SET meeting_day=excluded.meeting_day,
                segment_day=excluded.segment_day,job_id=excluded.job_id""",
                (*identity, str(meeting_day), str(segment_day), job_id),
            )

    def outcome(self, identity, job_id, state, error=None, retry_at=0, attempt=False):
        with self.ledger.connection() as db:
            db.execute(
                """UPDATE provider_files SET status=?,error=?,retry_at=?,attempts=attempts+?,job_id=?
                WHERE account=? AND host=? AND meeting=? AND file=?""",
                (state, error, retry_at, int(attempt), job_id, *identity),
            )
            db.execute(
                "INSERT OR REPLACE INTO run_files VALUES(?,?,?,?,?,?)", (job_id, *identity, state)
            )

    def due(self, account, host, root_name, instant):
        with self.ledger.connection() as db:
            # Include missing and damaged material found locally, even after a long outage.
            return [
                tuple(row)
                for row in db.execute(
                    """
                SELECT meeting,file FROM provider_files WHERE account=? AND host=?
                AND status<>'verified' AND retry_at<=?
                UNION SELECT a.meeting_id,a.file_id FROM archive_objects a WHERE a.account_id=? AND a.host_id=?
                AND a.root=? AND a.status<>'verified' AND coalesce(a.retry_at,0)<=?
                AND NOT EXISTS(SELECT 1 FROM provider_files f WHERE f.account=a.account_id AND f.host=a.host_id
                    AND f.meeting=a.meeting_id AND f.file=a.file_id AND f.retry_at>?)""",
                    (account, host, instant, account, host, root_name, instant, instant),
                )
            ]

    def retry_accounts(self, instant):
        with self.ledger.connection() as db:
            return [
                tuple(r)
                for r in db.execute(
                    """SELECT DISTINCT f.account,f.host
                FROM provider_files f LEFT JOIN zoom_cooldown z ON f.account=z.account
                LEFT JOIN retry_dispatch d ON f.account=d.account
                WHERE f.status NOT IN ('verified','action') AND f.retry_at<=? AND COALESCE(z.until_ts,0)<=?
                AND COALESCE(d.not_before,0)<=?""",
                    (instant, instant, instant),
                )
            ]

    def dispatched(self, accounts, instant):
        with self.ledger.connection() as db:
            db.executemany(
                "INSERT OR REPLACE INTO retry_dispatch VALUES(?,?)",
                ((a, instant + 900) for a in accounts),
            )

    def outstanding(self, account, host, root_name, target):
        with self.ledger.connection() as db:
            # A crash after publication can leave the provider row behind the archive ledger.
            db.execute(
                """UPDATE provider_files AS f SET status='verified',error=NULL,retry_at=0
                WHERE f.account=? AND f.host=? AND f.status IN ('retry','ready')
                AND EXISTS (SELECT 1 FROM archive_objects a WHERE a.root=? AND a.account_id=f.account
                    AND a.host_id=f.host AND a.meeting_id=f.meeting AND a.file_id=f.file
                    AND a.status='verified')""",
                (account, host, root_name),
            )
            return list(
                db.execute(
                    """SELECT f.meeting,f.file,
                    CASE WHEN a.status IS NOT NULL AND a.status<>'verified' AND f.status='verified'
                         THEN 'retry' ELSE f.status END AS pending_status
                FROM provider_files f LEFT JOIN archive_objects a ON a.root=? AND a.account_id=f.account
                    AND a.host_id=f.host AND a.meeting_id=f.meeting AND a.file_id=f.file
                WHERE f.account=? AND f.host=? AND (? IS NULL OR f.meeting_day=?)
                    AND (f.status<>'verified' OR a.status<>'verified')""",
                    (root_name, account, host, target, target),
                )
            )

    def defer(self, account, until):
        with self.ledger.connection() as db:
            db.execute(
                """INSERT INTO zoom_cooldown VALUES (?,?) ON CONFLICT(account) DO UPDATE SET
                          until_ts=MAX(until_ts,excluded.until_ts)""",
                (account, until),
            )

    def cooldown(self, account):
        with self.ledger.connection() as db:
            row = db.execute(
                "SELECT until_ts FROM zoom_cooldown WHERE account=?", (account,)
            ).fetchone()
            return row[0] if row else 0
