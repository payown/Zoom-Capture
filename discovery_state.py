"""Durable discovery checkpoints, provider inventory and per-run file outcomes."""

import json
from datetime import date, datetime, timedelta, timezone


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
                CREATE TABLE IF NOT EXISTS discovery_gaps(
                    account TEXT NOT NULL,host TEXT NOT NULL,first_day TEXT NOT NULL,last_day TEXT NOT NULL,
                    status TEXT NOT NULL,reason TEXT NOT NULL,retry_at REAL NOT NULL,
                    PRIMARY KEY(account,host,first_day,last_day));
                CREATE TABLE IF NOT EXISTS discovery_accounts(account TEXT PRIMARY KEY,name TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS listed_meetings(
                    account TEXT NOT NULL,host TEXT NOT NULL,first_day TEXT NOT NULL,last_day TEXT NOT NULL,
                    meeting TEXT NOT NULL,metadata TEXT NOT NULL,PRIMARY KEY(account,host,first_day,last_day,meeting));
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {r[1] for r in db.execute("PRAGMA table_info(provider_files)")}
            for field in ("meeting_start", "segment_start"):
                if field not in columns:
                    db.execute(f"ALTER TABLE provider_files ADD COLUMN {field} TEXT")
            if "missing_checks" not in columns:
                db.execute("ALTER TABLE provider_files ADD COLUMN missing_checks INTEGER NOT NULL DEFAULT 0")
            if "last_regular_day" not in {r[1] for r in db.execute("PRAGMA table_info(discovery_accounts)")}:
                db.execute("ALTER TABLE discovery_accounts ADD COLUMN last_regular_day TEXT")

    def account_name(self, account, name):
        with self.ledger.connection() as db:
            db.execute("""INSERT INTO discovery_accounts(account,name) VALUES(?,?)
                       ON CONFLICT(account) DO UPDATE SET name=excluded.name""", (account, name))

    def begin_roster(self, account, first, last, regular):
        with self.ledger.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if regular:
                prior = db.execute("SELECT last_regular_day FROM discovery_accounts WHERE account=?",
                                   (account,)).fetchone()[0]
                if prior:
                    first = min(first, date.fromisoformat(prior) + timedelta(days=1))
                db.execute("""UPDATE discovery_accounts SET last_regular_day=?
                           WHERE account=? AND (last_regular_day IS NULL OR last_regular_day<?)""",
                           (str(last), account, str(last)))
            db.execute("""INSERT OR REPLACE INTO discovery_gaps VALUES(?, '', ?, ?, 'checking',
                       'Checking recording host coverage.', 0)""", (account, str(first), str(last)))
        return first

    def gap(self, account, host, first, last, status, reason, retry_at):
        with self.ledger.connection() as db:
            db.execute("INSERT OR REPLACE INTO discovery_gaps VALUES(?,?,?,?,?,?,?)",
                       (account, host, str(first), str(last), status, reason, retry_at))

    def clear_interval(self, account, host, first, last):
        with self.ledger.connection() as db:
            db.execute("""DELETE FROM discovery_gaps AS g WHERE account=? AND host=? AND first_day=? AND last_day=?
                AND NOT EXISTS(SELECT 1 FROM listed_meetings q WHERE q.account=g.account AND q.host=g.host
                  AND q.first_day=g.first_day AND q.last_day=g.last_day)""",
                       (account, host, str(first), str(last)))

    def listed(self, account, host, first, last, meeting, metadata):
        identity = (account, host, str(first), str(last), meeting)
        with self.ledger.connection() as db:
            old = db.execute("""SELECT metadata FROM listed_meetings WHERE account=? AND host=?
                             AND first_day=? AND last_day=? AND meeting=?""", identity).fetchone()
            if old:
                previous_count = json.loads(old[0]).get("recording_count")
                current_count = metadata.get("recording_count")
                if type(previous_count) is int and (type(current_count) is not int or previous_count > current_count):
                    metadata["recording_count"] = previous_count
                metadata["incomplete_file_list"] = True
            db.execute("INSERT OR REPLACE INTO listed_meetings VALUES(?,?,?,?,?,?)",
                       (*identity, json.dumps(metadata)))

    def drain(self, account, host, first, last):
        last_id = 0
        while True:
            with self.ledger.connection() as db:
                row = db.execute("""SELECT rowid,metadata FROM listed_meetings
                    WHERE account=? AND host=? AND first_day=? AND last_day=? AND rowid>?
                    ORDER BY rowid LIMIT 1""", (account, host, str(first), str(last), last_id)).fetchone()
            if row is None:
                break
            last_id = row[0]
            yield last_id, json.loads(row[1])

    def finish_listed(self, row_id):
        with self.ledger.connection() as db:
            db.execute("DELETE FROM listed_meetings WHERE rowid=?", (row_id,))

    def gap_ranges(self, account, host, instant=None):
        with self.ledger.connection() as db:
            rows = db.execute("""SELECT first_day,last_day FROM discovery_gaps WHERE account=? AND host=?
                AND (? IS NULL OR (retry_at<=? AND status NOT IN ('departed','unavailable')))
                ORDER BY first_day,last_day""", (account, host, instant, instant)).fetchall()
            return [(date.fromisoformat(r[0]), date.fromisoformat(r[1])) for r in rows]

    def note_selector(self, account, host, ranges):
        # Persist each yielded selector before advancing a roster page. The account
        # marker survives until the entire roster has been exhausted successfully.
        with self.ledger.connection() as db:
            for first, last in ranges:
                db.executemany("""INSERT OR IGNORE INTO discovery_gaps VALUES(?,?,?,?,'retry',
                                'Awaiting recording inventory after roster discovery.',0)""",
                               ((account, host, str(a), str(b)) for a, b in windows(first, last)))

    def roster_complete(self, account):
        with self.ledger.connection() as db:
            db.execute("DELETE FROM discovery_gaps WHERE account=? AND host=''", (account,))

    def roster(self, account, active):
        """Keep formerly eligible work visible, without reading outside current host coverage."""
        with self.ledger.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            known = db.execute("""SELECT DISTINCT host FROM provider_files WHERE account=? AND status<>'verified'
                    UNION SELECT host FROM discovery_gaps WHERE account=? AND host<>''""",
                               (account, account)).fetchall()
            for (host,) in known:
                if host in active:
                    db.execute("""UPDATE provider_files SET status='retry', retry_at=0, error=NULL
                                WHERE account=? AND host=? AND status='departed'""", (account, host))
                    db.execute("""UPDATE discovery_gaps SET status='retry',retry_at=0,reason='Host returned to coverage.'
                                WHERE account=? AND host=? AND status='departed'""", (account, host))
                else:
                    reason = "Host left configured coverage. Confirm the intended host and recording disposition."
                    db.execute("""UPDATE provider_files SET status='departed', error=?
                                WHERE account=? AND host=? AND status<>'verified'""", (reason, account, host))
                    db.execute("""UPDATE discovery_gaps SET status='departed',reason=?
                                WHERE account=? AND host=?""", (reason, account, host))

    def coverage(self, account=None, limit=100, offset=0, day=None):
        query = """WITH gaps AS (
            SELECT account,host,first_day,last_day,status,reason,retry_at,NULL AS meeting,NULL AS file FROM discovery_gaps
            UNION ALL SELECT account,host,meeting_day,meeting_day,status,error,0,meeting,file
                      FROM provider_files WHERE status IN ('departed','action','integrity_review'))
            SELECT g.*,COALESCE(a.name,g.account) AS account_name FROM gaps g
            LEFT JOIN discovery_accounts a USING(account) WHERE (? IS NULL OR g.account=?)
                  AND (? IS NULL OR (? BETWEEN first_day AND last_day))"""
        params = (account, account, day, day)
        with self.ledger.connection() as db:
            rows = db.execute(query + " ORDER BY first_day,account,host,last_day,meeting,file LIMIT ? OFFSET ?",
                              (*params, limit, offset)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM (" + query + ")", params).fetchone()[0]
        result = [dict(r) for r in rows]
        for r in result:
            r["retry_at"] = (datetime.fromtimestamp(r["retry_at"], timezone.utc).isoformat()
                             if r["retry_at"] and r["status"] not in ("departed","unavailable") else None)
        return result, total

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

    def discovered(self, identity, meeting_day, segment_day, job_id, meeting_start=None, segment_start=None):
        with self.ledger.connection() as db:
            db.execute(
                """INSERT INTO provider_files(account,host,meeting,file,meeting_day,segment_day,status,error,
                    attempts,retry_at,job_id,meeting_start,segment_start) VALUES(?,?,?,?,?,?,'ready',NULL,0,0,?,?,?)
                ON CONFLICT(account,host,meeting,file) DO UPDATE SET meeting_day=excluded.meeting_day,
                segment_day=COALESCE(substr(excluded.segment_start,1,10),substr(provider_files.segment_start,1,10),
                                     excluded.segment_day),
                job_id=excluded.job_id,meeting_start=excluded.meeting_start,missing_checks=0,
                segment_start=COALESCE(excluded.segment_start,provider_files.segment_start)""",
                (*identity, str(meeting_day), str(segment_day), job_id, meeting_start, segment_start),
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

    def missing(self, identity, job_id, instant):
        """Only complete occurrence detail reads count as evidence of a missing file."""
        with self.ledger.connection() as db:
            db.execute("""UPDATE provider_files SET missing_checks=missing_checks+1
                       WHERE account=? AND host=? AND meeting=? AND file=?""", identity)
            row = db.execute("""SELECT missing_checks FROM provider_files
                             WHERE account=? AND host=? AND meeting=? AND file=?""", identity).fetchone()
            action = row is not None and row[0] >= 3
            status = "action" if action else "retry"
            message = ("Repeated completed detail reads omitted this file. Check source retention and access."
                       if action else "A completed recording detail read omitted this file. Retry scheduled.")
            db.execute("""UPDATE provider_files SET status=?,error=?,retry_at=?,job_id=?
                       WHERE account=? AND host=? AND meeting=? AND file=?""",
                       (status, message, instant + (86400 if action else 900), job_id, *identity))
            db.execute("INSERT OR REPLACE INTO run_files VALUES(?,?,?,?,?,?)", (job_id, *identity, status))
        return action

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
                AND a.root=? AND a.status NOT IN ('verified','cloud_only') AND coalesce(a.retry_at,0)<=?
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
                WHERE f.status NOT IN ('verified','action','departed') AND f.retry_at<=? AND COALESCE(z.until_ts,0)<=?
                AND COALESCE(d.not_before,0)<=?
                UNION SELECT g.account,g.host FROM discovery_gaps g LEFT JOIN zoom_cooldown z ON g.account=z.account
                    LEFT JOIN retry_dispatch d ON g.account=d.account WHERE g.status NOT IN ('departed','unavailable')
                    AND g.retry_at<=? AND COALESCE(z.until_ts,0)<=? AND COALESCE(d.not_before,0)<=?""",
                    (instant,) * 6,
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
                    AND a.status IN ('verified','cloud_only'))""",
                (account, host, root_name),
            )
            return list(
                db.execute(
                    """SELECT f.meeting,f.file,
                    CASE WHEN a.status IS NOT NULL AND a.status NOT IN ('verified','cloud_only') AND f.status='verified'
                         THEN 'retry' ELSE f.status END AS pending_status
                FROM provider_files f LEFT JOIN archive_objects a ON a.root=? AND a.account_id=f.account
                    AND a.host_id=f.host AND a.meeting_id=f.meeting AND a.file_id=f.file
                WHERE f.account=? AND f.host=? AND (? IS NULL OR f.meeting_day=?)
                    AND (f.status<>'verified' OR a.status NOT IN ('verified','cloud_only'))""",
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
