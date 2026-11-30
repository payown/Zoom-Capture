"""Account-scoped SQLite analytics. Archival ownership lives in the archive ledger."""

import csv
import io
from collections import defaultdict
import logging
import os
import sqlite3
from contextlib import closing, contextmanager, nullcontext
from datetime import date, timedelta
from pathlib import Path

from archive_store import ArchiveStore
from runtime_check import configure_journal

logger = logging.getLogger(__name__)
DEFAULT_DB_PATH = Path(__file__).parent / "zoom_capture.db"
RECORDING_COLUMNS = """id TEXT NOT NULL, account_id TEXT NOT NULL, meeting_id TEXT,
 meeting_topic TEXT, meeting_type INTEGER, host_email TEXT, recording_start TEXT,
 recording_end TEXT, duration_minutes INTEGER, file_type TEXT, file_size INTEGER,
 file_path TEXT, download_time TEXT, zoom_total_size INTEGER,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(account_id,id)"""
PARTICIPANT_COLUMNS = """id INTEGER PRIMARY KEY, meeting_id TEXT NOT NULL,
 participant_name TEXT, participant_email TEXT, join_time TEXT, leave_time TEXT,
 duration_seconds INTEGER, account_id TEXT, collected_at TEXT"""
FILE_STATUS = """SELECT r.*, EXISTS(SELECT 1 FROM archive_objects a WHERE a.root=?
 AND a.status='verified' AND a.account_id=r.account_id AND a.meeting_id=r.meeting_id
 AND a.file_id=r.id) verified FROM recordings r"""
MEETINGS = """
 SELECT account_id, meeting_id, MAX(meeting_topic) meeting_topic, MAX(meeting_type) meeting_type,
 MAX(host_email) host_email, MIN(recording_start) recording_start,
 COALESCE(MAX(duration_minutes),0) duration_minutes, COUNT(*) file_count,
 COALESCE(SUM(file_size),0) total_size, SUM(verified) download_count,
 CASE WHEN COUNT(CASE WHEN UPPER(file_type)='M4A' THEN 1 END)>0 AND
      COUNT(CASE WHEN UPPER(file_type)='M4A' AND verified=0 THEN 1 END)=0
 THEN 1 ELSE 0 END downloaded
 FROM file_status {where_clause} GROUP BY account_id, meeting_id
"""


def _csv(headers, records):
    def cell(value):
        if isinstance(value, str) and (
            value[:1] in ("\r", "\n", "\t")
            or value.lstrip().startswith(("=", "+", "-", "@"))
        ):
            return "'" + value
        return value

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows([cell(v) for v in row] for row in records)
    return output.getvalue()


class StatsManager:
    def __init__(self, db_path=DEFAULT_DB_PATH, archive_root=None, attendance_config=None):
        self.db_path = Path(db_path)
        self._db_path = self.db_path
        self._archive_root = archive_root
        self._attendance_config = attendance_config
        self._worker_root = None

    def sync_archive_status(self, root):
        """Set the scope for standalone worker reports. Web reports read the current config."""
        self._worker_root = root

    def _scope(self):
        root = (
            self._archive_root()
            if self._archive_root is not None
            else self._worker_root
        )
        return os.path.normcase(str(Path(root).absolute())) if root else ""

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.db_path, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn

    def init_db(self):
        # The service's private state directory also protects SQLite's WAL and SHM files.
        fd = os.open(self.db_path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self.connection() as conn:
            configure_journal(conn)
            conn.execute("BEGIN IMMEDIATE")
            cols = conn.execute("PRAGMA table_info(recordings)").fetchall()
            if cols and [r["name"] for r in cols if r["pk"]] == ["id"]:
                conn.execute(
                    "ALTER TABLE recordings RENAME TO recordings_before_account_key"
                )
                conn.execute(f"CREATE TABLE recordings ({RECORDING_COLUMNS})")
                names = ",".join(r["name"] for r in cols)
                valid = "typeof(id)='text' AND length(trim(id))>0 AND typeof(account_id)='text' AND length(trim(account_id))>0"
                conn.execute(f"""CREATE TABLE legacy_recording_exceptions AS
                    SELECT rowid AS legacy_rowid,* FROM recordings_before_account_key WHERE NOT ({valid})""")
                conn.execute(
                    f"INSERT INTO recordings ({names}) SELECT {names} FROM recordings_before_account_key WHERE {valid}"
                )
                conn.execute("DROP TABLE recordings_before_account_key")
            else:
                conn.execute(
                    f"CREATE TABLE IF NOT EXISTS recordings ({RECORDING_COLUMNS})"
                )
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS meeting_participants ({PARTICIPANT_COLUMNS})"
            )
            fields = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(meeting_participants)")
            }
            if "account_id" not in fields:
                conn.execute(
                    "ALTER TABLE meeting_participants ADD COLUMN account_id TEXT"
                )
                # Never attribute legacy attendance across accounts when the owner is ambiguous.
                conn.execute("""UPDATE meeting_participants AS p SET account_id=(
                    SELECT MIN(account_id) FROM recordings WHERE meeting_id=p.meeting_id
                    HAVING COUNT(DISTINCT account_id)=1)""")
            if "collected_at" not in fields:
                conn.execute(
                    "ALTER TABLE meeting_participants ADD COLUMN collected_at TEXT"
                )
                conn.execute(
                    "UPDATE meeting_participants SET collected_at=CURRENT_TIMESTAMP"
                )
            conn.execute("""CREATE TABLE IF NOT EXISTS attendance_snapshots (
                account_id TEXT NOT NULL, meeting_id TEXT NOT NULL, collected_at TEXT NOT NULL,
                PRIMARY KEY(account_id,meeting_id))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS legacy_import_report (
                item INTEGER PRIMARY KEY, disposition TEXT NOT NULL, reason TEXT NOT NULL)""")
            for name, columns in (
                ("account", "account_id"),
                ("start", "recording_start"),
                ("meeting", "account_id,meeting_id"),
                ("downloaded", "download_time"),
            ):
                conn.execute(
                    f"CREATE INDEX IF NOT EXISTS idx_recordings_{name} ON recordings({columns})"
                )
            conn.execute("""CREATE INDEX IF NOT EXISTS idx_participants_account_meeting
                           ON meeting_participants(account_id,meeting_id)""")

        ArchiveStore(self.db_path)
        with self.connection() as conn:
            conn.execute("""CREATE INDEX IF NOT EXISTS archive_reporting
                ON archive_objects(root,account_id,meeting_id,file_id,status)""")

    def close(self):
        """Connections close at the end of each operation."""

    def migrate_from_config(self, config_manager):
        """Merge valid historical hints idempotently, retaining all original JSON entries."""
        history = config_manager.load()["downloaded_recordings"]
        migrated = 0
        candidates = defaultdict(list)
        with self.connection() as conn:
            conn.execute("DELETE FROM legacy_import_report")
            for number, entry in enumerate(history, 1):
                entry = entry if isinstance(entry, dict) else {}
                account, rec, path, when = (
                    entry.get(k, "")
                    for k in (
                        "account_id",
                        "recording_id",
                        "file_path",
                        "download_time",
                    )
                )
                if (
                    not all(isinstance(v, str) for v in (account, rec, path, when))
                    or not account.strip()
                    or not rec.strip()
                ):
                    conn.execute(
                        "INSERT INTO legacy_import_report VALUES(?,'invalid','Incomplete or invalid fields')",
                        (number,),
                    )
                    continue
                candidates[account, rec].append((number, path, when))
            for (account, rec), items in candidates.items():
                old = conn.execute(
                    "SELECT file_path,download_time FROM recordings WHERE account_id=? AND id=?",
                    (account, rec),
                ).fetchone()
                paths = {p for _, p, _ in items if p}
                times = {t for _, _, t in items if t}
                if old:
                    if old[0]:
                        paths.add(old[0])
                    if old[1]:
                        times.add(old[1])
                conflict = len(paths) > 1 or len(times) > 1
                disposition, reason = (
                    ("conflict", "Competing path or time hints")
                    if conflict
                    else ("accepted", "Historical hint only")
                )
                conn.executemany(
                    "INSERT INTO legacy_import_report VALUES(?,?,?)",
                    [(i, disposition, reason) for i, _, _ in items],
                )
                if conflict:
                    continue
                path, when = next(iter(paths), ""), next(iter(times), "")
                cursor = conn.execute(
                    """INSERT INTO recordings(id,account_id,file_path,download_time)
                    VALUES(?,?,NULLIF(?,''),NULLIF(?,'')) ON CONFLICT(account_id,id) DO UPDATE SET
                    file_path=COALESCE(NULLIF(recordings.file_path,''),excluded.file_path),
                    download_time=COALESCE(NULLIF(recordings.download_time,''),excluded.download_time)
                    WHERE (NULLIF(recordings.file_path,'') IS NULL AND excluded.file_path IS NOT NULL)
                    OR (NULLIF(recordings.download_time,'') IS NULL AND excluded.download_time IS NOT NULL)""",
                    (rec, account, path, when),
                )
                migrated += cursor.rowcount
            skipped = conn.execute(
                "SELECT count(*) FROM legacy_import_report WHERE disposition!='accepted'"
            ).fetchone()[0]
        if skipped:
            logger.warning(
                "%d legacy archive entries need review and remain in configuration",
                skipped,
            )
        return migrated

    def record_meeting_data(self, meeting, account_id):
        mid = meeting.get("uuid") or meeting.get("id")
        if not mid:
            raise ValueError("Meeting identity is missing.")
        columns = (
            "meeting_id",
            "meeting_topic",
            "meeting_type",
            "host_email",
            "recording_start",
            "recording_end",
            "duration_minutes",
            "file_type",
            "file_size",
            "zoom_total_size",
        )
        sql = (
            "INSERT INTO recordings(id,account_id,"
            + ",".join(columns)
            + ") VALUES("
            + ",".join("?" for _ in range(len(columns) + 2))
            + ") ON CONFLICT(account_id,id) DO UPDATE SET "
            + ",".join(f"{c}=COALESCE(excluded.{c},recordings.{c})" for c in columns)
        )
        with self.connection() as conn:
            for item in meeting.get("recording_files", []):
                if item.get("id"):
                    conn.execute(
                        sql,
                        (
                            item["id"],
                            account_id,
                            mid,
                            meeting.get("topic"),
                            meeting.get("type"),
                            meeting.get("host_email"),
                            meeting.get("start_time"),
                            item.get("recording_end"),
                            meeting.get("duration"),
                            item.get("file_type"),
                            item.get("file_size"),
                            meeting.get("total_size"),
                        ),
                    )

    def _account_for(self, conn, field, value):
        rows = conn.execute(
            f"SELECT DISTINCT account_id FROM recordings WHERE {field}=?", (value,)
        ).fetchall()
        if len(rows) != 1:
            raise ValueError(
                "An explicit account is required for this recording or meeting."
            )
        return rows[0][0]

    def record_download(self, recording_id, file_path, account_id=None):
        with self.connection() as conn:
            account_id = account_id or self._account_for(conn, "id", recording_id)
            conn.execute(
                "UPDATE recordings SET file_path=?,download_time=CURRENT_TIMESTAMP WHERE account_id=? AND id=?",
                (str(file_path), account_id, recording_id),
            )

    def is_recording_downloaded(self, recording_id):
        """Historical analytics hint. The archive ledger verifies real files for worker decisions."""
        with self.connection() as conn:
            return bool(
                conn.execute(
                    "SELECT 1 FROM recordings WHERE id=? AND download_time IS NOT NULL",
                    (recording_id,),
                ).fetchone()
            )

    def participants_collected(self, account_id, meeting_id):
        with self.connection() as conn:
            return bool(
                conn.execute(
                    "SELECT 1 FROM attendance_snapshots WHERE account_id=? AND meeting_id=?",
                    (account_id, meeting_id),
                ).fetchone()
            )

    @staticmethod
    def _attendance_allowed(conn, account_id, meeting_id, settings):
        if settings is None:
            return True
        if not settings["collect_participants"]:
            return False
        row = conn.execute(
            """SELECT date(MIN(NULLIF(recording_start,''))) >= date('now',?)
               FROM recordings WHERE account_id=? AND meeting_id=?""",
            (f"-{settings['participant_retention_days']} days", account_id, meeting_id),
        ).fetchone()
        return bool(row[0])

    def may_collect_participants(self, account_id, meeting_id):
        if self._attendance_config is None:
            return True
        with self._attendance_config.attendance_policy() as settings, self.connection() as conn:
            return self._attendance_allowed(conn, account_id, meeting_id, settings)

    def record_participants(self, meeting_id, participants, account_id=None):
        # The same interprocess lock that commits settings protects the policy
        # check through SQLite commit. A fetch may have started under an older policy.
        policy = self._attendance_config
        guard = policy.attendance_policy() if policy is not None else nullcontext(None)
        with guard as settings, self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            account_id = account_id or self._account_for(conn, "meeting_id", meeting_id)
            if not self._attendance_allowed(conn, account_id, meeting_id, settings):
                return False
            conn.execute(
                "DELETE FROM meeting_participants WHERE account_id=? AND meeting_id=?",
                (account_id, meeting_id),
            )
            conn.executemany(
                """INSERT INTO meeting_participants(account_id,meeting_id,participant_name,
                participant_email,join_time,leave_time,duration_seconds,collected_at)
                VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
                (
                    (
                        account_id,
                        meeting_id,
                        p.get("name", ""),
                        p.get("user_email", ""),
                        p.get("join_time", ""),
                        p.get("leave_time", ""),
                        p.get("duration"),
                    )
                    for p in participants
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO attendance_snapshots VALUES(?,?,CURRENT_TIMESTAMP)",
                (account_id, meeting_id),
            )
        return True

    def purge_participants(self, retention_days):
        if type(retention_days) is not int or not 1 <= retention_days <= 3650:
            raise ValueError("Invalid attendance retention.")
        with self.connection() as conn:
            for table in ("meeting_participants", "attendance_snapshots"):
                conn.execute(
                    f"""DELETE FROM {table} AS p WHERE COALESCE((
                    SELECT date(MIN(NULLIF(recording_start,''))) FROM recordings r WHERE r.account_id=p.account_id
                    AND r.meeting_id=p.meeting_id),date(p.collected_at),'0001-01-01') < date('now',?)""",
                    (f"-{retention_days} days",),
                )

    def apply_attendance_retention(self, config):
        guard = (self._attendance_config.attendance_policy() if self._attendance_config is not None
                 else nullcontext(config.get_settings()))
        with guard as policy:
            self.purge_participants(policy.get("participant_retention_days", 30))

    def _rows(self, query, args=()):
        with self.connection() as conn:
            return [dict(row) for row in conn.execute(query, args)]

    def _report(self, query, from_date=None, to_date=None, account_id=None, args=()):
        where = ["NULLIF(meeting_id,'') IS NOT NULL"]
        values = []
        if from_date and to_date:
            where.extend(("recording_start >= ?", "recording_start < ?"))
            values.extend(
                (
                    date.fromisoformat(from_date).isoformat(),
                    (date.fromisoformat(to_date) + timedelta(days=1)).isoformat(),
                )
            )
        if account_id:
            where.append("account_id=?")
            values.append(account_id)
        meetings = MEETINGS.format(where_clause="WHERE " + " AND ".join(where))
        return self._rows(
            "WITH file_status AS ("
            + FILE_STATUS
            + "), meetings AS ("
            + meetings
            + ") "
            + query,
            [self._scope(), *values, *args],
        )

    def get_summary(self):
        return self._report("""SELECT
            (SELECT COUNT(*) FROM file_status) total_recordings,
            (SELECT COALESCE(SUM(verified),0) FROM file_status) total_downloaded,
            (SELECT COALESCE(SUM(file_size),0) FROM file_status) total_file_size,
            COUNT(*) total_meetings, COALESCE(SUM(duration_minutes),0) total_duration_minutes
            FROM meetings""")[0]

    def get_meetings_by_date_range(self, from_date, to_date, account_id=None):
        return self._report(
            "SELECT * FROM meetings ORDER BY recording_start DESC,account_id,meeting_id",
            from_date,
            to_date,
            account_id,
        )

    def get_daily_stats(self, from_date, to_date, account_id=None):
        return self._report(
            """SELECT substr(recording_start,1,10) stat_date,COUNT(*) meetings,
            SUM(file_count) recordings,SUM(duration_minutes) duration_minutes,SUM(total_size) total_size
            FROM meetings GROUP BY stat_date ORDER BY stat_date""",
            from_date,
            to_date,
            account_id,
        )

    def get_monthly_rollup(self, from_date, to_date, account_id=None):
        return self._report(
            """SELECT substr(recording_start,1,7) month,COUNT(*) meetings,SUM(file_count) recordings,
            SUM(duration_minutes) total_minutes,SUM(total_size) total_size,SUM(download_count) downloaded
            FROM meetings GROUP BY month ORDER BY month""",
            from_date,
            to_date,
            account_id,
        )

    def get_stats_by_account(self):
        return self._report("""SELECT account_id,COUNT(*) meeting_count,SUM(file_count) recording_count,
            SUM(total_size) total_size,SUM(duration_minutes) total_minutes FROM meetings GROUP BY account_id""")

    def get_top_topics(self, limit=20):
        return self._report(
            """SELECT meeting_topic,COUNT(*) meeting_count,SUM(duration_minutes) total_minutes
            FROM meetings WHERE meeting_topic IS NOT NULL GROUP BY meeting_topic ORDER BY meeting_count DESC LIMIT ?""",
            args=(max(1, min(200, limit)),),
        )

    def get_meeting_type_distribution(self):
        labels = {
            1: "Instant",
            2: "Scheduled",
            3: "Recurring (no fixed time)",
            8: "Recurring (fixed time)",
        }
        rows = self._report("""SELECT meeting_type type_id,COUNT(*) count FROM meetings WHERE meeting_type IS NOT NULL
                            GROUP BY meeting_type ORDER BY count DESC""")
        return [r | {"type": labels.get(r["type_id"], "Other")} for r in rows]

    def get_participants_by_meeting(self, meeting_id, account_id=None):
        with self.connection() as conn:
            account_id = account_id or self._account_for(conn, "meeting_id", meeting_id)
            return [
                dict(r)
                for r in conn.execute(
                    """SELECT participant_name,participant_email,join_time,leave_time,
                duration_seconds FROM meeting_participants WHERE account_id=? AND meeting_id=? ORDER BY join_time""",
                    (account_id, meeting_id),
                )
            ]

    def get_participant_summary(self, from_date, to_date, account_id=None):
        return self._report(
            """SELECT participant_name,participant_email,COUNT(*) meetings_attended,SUM(seconds) total_seconds
            FROM (SELECT p.account_id,p.meeting_id,participant_name,participant_email,SUM(duration_seconds) seconds
            FROM meeting_participants p JOIN meetings m USING(account_id,meeting_id)
            GROUP BY p.account_id,p.meeting_id,participant_name,participant_email)
            GROUP BY participant_name,participant_email ORDER BY meetings_attended DESC""",
            from_date,
            to_date,
            account_id,
        )

    export_meetings_json = get_meetings_by_date_range

    def export_meetings_csv(self, from_date, to_date, account_id=None):
        rows = self.get_meetings_by_date_range(from_date, to_date, account_id)
        return _csv(
            [
                "Meeting Topic",
                "Date",
                "Duration (min)",
                "Host",
                "Files",
                "Total Size (bytes)",
                "Downloaded",
                "Account ID",
            ],
            (
                (
                    r["meeting_topic"],
                    r["recording_start"][:10],
                    r["duration_minutes"],
                    r["host_email"],
                    r["file_count"],
                    r["total_size"],
                    "Yes" if r["downloaded"] else "No",
                    r["account_id"],
                )
                for r in rows
            ),
        )

    def export_monthly_rollup_csv(self, from_date, to_date, account_id=None):
        rows = self.get_monthly_rollup(from_date, to_date, account_id)
        return _csv(
            [
                "Month",
                "Meetings",
                "Recordings",
                "Total Minutes",
                "Total Size (bytes)",
                "Downloaded",
            ],
            (r.values() for r in rows),
        )

    def export_participants_csv(self, from_date, to_date, account_id=None):
        rows = self._report(
            """SELECT m.meeting_topic,substr(m.recording_start,1,10) day,p.participant_name,
            p.participant_email,p.join_time,p.leave_time,p.duration_seconds FROM meeting_participants p
            JOIN meetings m USING(account_id,meeting_id) ORDER BY m.recording_start,p.join_time""",
            from_date,
            to_date,
            account_id,
        )
        return _csv(
            [
                "Meeting Topic",
                "Date",
                "Participant Name",
                "Email",
                "Join Time",
                "Leave Time",
                "Duration (seconds)",
            ],
            (r.values() for r in rows),
        )
