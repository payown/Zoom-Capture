"""SQLite-backed statistics manager for Zoom meeting and recording data."""

import csv
import io
import json
import logging
import sqlite3
from datetime import datetime, date
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(__file__).parent / "zoom_capture.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS recordings (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    meeting_id TEXT,
    meeting_topic TEXT,
    meeting_type INTEGER,
    host_email TEXT,
    recording_start TEXT,
    recording_end TEXT,
    duration_minutes INTEGER,
    file_type TEXT,
    file_size INTEGER,
    file_path TEXT,
    download_time TEXT,
    zoom_total_size INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS meeting_participants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id TEXT NOT NULL,
    participant_name TEXT,
    participant_email TEXT,
    join_time TEXT,
    leave_time TEXT,
    duration_seconds INTEGER
);

CREATE TABLE IF NOT EXISTS daily_stats (
    stat_date TEXT PRIMARY KEY,
    total_meetings INTEGER DEFAULT 0,
    total_recordings INTEGER DEFAULT 0,
    total_duration_minutes INTEGER DEFAULT 0,
    total_file_size INTEGER DEFAULT 0,
    total_downloaded INTEGER DEFAULT 0,
    computed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_recordings_account ON recordings(account_id);
CREATE INDEX IF NOT EXISTS idx_recordings_start ON recordings(recording_start);
CREATE INDEX IF NOT EXISTS idx_recordings_downloaded ON recordings(download_time);
CREATE INDEX IF NOT EXISTS idx_participants_meeting ON meeting_participants(meeting_id);
"""


class StatsManager:
    """SQLite-backed statistics manager for Zoom recording and meeting data."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH):
        self._db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
        return self._conn

    def init_db(self) -> None:
        """Create tables and indexes if they don't exist."""
        conn = self._get_conn()
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        logger.info("Stats database initialized at %s", self._db_path)

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    # --- Migration ---

    def migrate_from_config(self, config_manager) -> int:
        """Migrate downloaded_recordings from config.json to SQLite.

        Returns the number of records migrated.
        """
        config = config_manager.load()
        recordings = config.get("downloaded_recordings", [])
        if not recordings:
            return 0

        conn = self._get_conn()
        migrated = 0
        for rec in recordings:
            rec_id = rec.get("recording_id", "")
            if not rec_id:
                continue
            try:
                conn.execute(
                    """INSERT OR IGNORE INTO recordings (id, account_id, file_path, download_time)
                       VALUES (?, ?, ?, ?)""",
                    (rec_id, rec.get("account_id", ""),
                     rec.get("file_path", ""), rec.get("download_time", "")),
                )
                migrated += 1
            except sqlite3.Error as e:
                logger.warning("Failed to migrate recording %s: %s", rec_id, e)

        conn.commit()

        # Remove downloaded_recordings from config
        if migrated > 0:
            config.pop("downloaded_recordings", None)
            config_manager.save(config)
            logger.info("Migrated %d recordings from config.json to SQLite", migrated)

        return migrated

    # --- Data Ingestion ---

    def record_meeting_data(self, meeting: dict, account_id: str) -> None:
        """Store full meeting metadata from a Zoom API list_recordings response.

        Inserts one row per recording file in the meeting.
        """
        conn = self._get_conn()
        meeting_id = meeting.get("uuid", meeting.get("id", ""))
        topic = meeting.get("topic", "Untitled Meeting")
        meeting_type = meeting.get("type")
        host_email = meeting.get("host_email", "")
        start_time = meeting.get("start_time", "")
        duration = meeting.get("duration")
        total_size = meeting.get("total_size")

        for rec_file in meeting.get("recording_files", []):
            rec_id = rec_file.get("id", "")
            if not rec_id:
                continue
            try:
                conn.execute(
                    """INSERT OR IGNORE INTO recordings
                       (id, account_id, meeting_id, meeting_topic, meeting_type,
                        host_email, recording_start, recording_end, duration_minutes,
                        file_type, file_size, zoom_total_size)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (rec_id, account_id, meeting_id, topic, meeting_type,
                     host_email, start_time,
                     rec_file.get("recording_end", ""),
                     duration,
                     rec_file.get("file_type", ""),
                     rec_file.get("file_size"),
                     total_size),
                )
            except sqlite3.Error as e:
                logger.warning("Failed to store recording %s: %s", rec_id, e)

        conn.commit()

    def record_download(self, recording_id: str, file_path: str) -> None:
        """Mark a recording as downloaded with its local file path."""
        conn = self._get_conn()
        now = datetime.now().isoformat()
        conn.execute(
            """UPDATE recordings SET file_path = ?, download_time = ? WHERE id = ?""",
            (file_path, now, recording_id),
        )
        conn.commit()

    def is_recording_downloaded(self, recording_id: str) -> bool:
        """Check if a recording has already been downloaded."""
        conn = self._get_conn()
        row = conn.execute(
            "SELECT download_time FROM recordings WHERE id = ? AND download_time IS NOT NULL",
            (recording_id,),
        ).fetchone()
        return row is not None

    def record_participants(self, meeting_id: str, participants: list[dict]) -> None:
        """Store participant data for a meeting."""
        conn = self._get_conn()
        for p in participants:
            try:
                conn.execute(
                    """INSERT INTO meeting_participants
                       (meeting_id, participant_name, participant_email,
                        join_time, leave_time, duration_seconds)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (meeting_id,
                     p.get("name", ""),
                     p.get("user_email", ""),
                     p.get("join_time", ""),
                     p.get("leave_time", ""),
                     p.get("duration")),
                )
            except sqlite3.Error as e:
                logger.warning("Failed to store participant for meeting %s: %s",
                               meeting_id, e)
        conn.commit()

    # --- Queries ---

    def get_summary(self) -> dict:
        """Get overall stats summary."""
        conn = self._get_conn()

        row = conn.execute("""
            SELECT
                COUNT(DISTINCT meeting_id) as total_meetings,
                COALESCE(SUM(CASE WHEN file_type = 'M4A' THEN duration_minutes ELSE 0 END), 0)
                    / MAX(COUNT(DISTINCT CASE WHEN file_type = 'M4A' THEN meeting_id END), 1)
                    * COUNT(DISTINCT meeting_id) as est_total_minutes,
                COALESCE(SUM(file_size), 0) as total_file_size,
                COUNT(CASE WHEN download_time IS NOT NULL THEN 1 END) as total_downloaded,
                COUNT(*) as total_recordings
            FROM recordings
        """).fetchone()

        return {
            "total_meetings": row["total_meetings"] if row else 0,
            "total_duration_minutes": row["est_total_minutes"] if row else 0,
            "total_file_size": row["total_file_size"] if row else 0,
            "total_downloaded": row["total_downloaded"] if row else 0,
            "total_recordings": row["total_recordings"] if row else 0,
        }

    def get_meetings_by_date_range(self, from_date: str, to_date: str,
                                    account_id: Optional[str] = None) -> list[dict]:
        """Get meeting-level summary within a date range."""
        conn = self._get_conn()
        query = """
            SELECT meeting_id, meeting_topic, meeting_type, host_email,
                   recording_start, duration_minutes, account_id,
                   COUNT(*) as file_count,
                   SUM(file_size) as total_size,
                   MAX(CASE WHEN download_time IS NOT NULL THEN 1 ELSE 0 END) as downloaded
            FROM recordings
            WHERE recording_start >= ? AND recording_start <= ?
        """
        params: list = [from_date, to_date + "T23:59:59"]
        if account_id:
            query += " AND account_id = ?"
            params.append(account_id)
        query += " GROUP BY meeting_id ORDER BY recording_start DESC"

        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def get_daily_stats(self, from_date: str, to_date: str) -> list[dict]:
        """Get aggregated stats per day for charting."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT
                DATE(recording_start) as stat_date,
                COUNT(DISTINCT meeting_id) as meetings,
                COUNT(*) as recordings,
                COALESCE(SUM(DISTINCT duration_minutes), 0) as duration_minutes,
                COALESCE(SUM(file_size), 0) as total_size
            FROM recordings
            WHERE DATE(recording_start) >= ? AND DATE(recording_start) <= ?
            GROUP BY DATE(recording_start)
            ORDER BY stat_date
        """, (from_date, to_date)).fetchall()
        return [dict(r) for r in rows]

    def get_top_topics(self, limit: int = 20) -> list[dict]:
        """Get most frequent meeting topics."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT meeting_topic, COUNT(DISTINCT meeting_id) as meeting_count,
                   COALESCE(SUM(duration_minutes), 0) as total_minutes
            FROM recordings
            WHERE meeting_topic IS NOT NULL
            GROUP BY meeting_topic
            ORDER BY meeting_count DESC
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def get_meeting_type_distribution(self) -> list[dict]:
        """Get count of meetings by type."""
        conn = self._get_conn()
        type_labels = {1: "Instant", 2: "Scheduled", 3: "Recurring (no fixed time)",
                       8: "Recurring (fixed time)"}
        rows = conn.execute("""
            SELECT meeting_type, COUNT(DISTINCT meeting_id) as count
            FROM recordings
            WHERE meeting_type IS NOT NULL
            GROUP BY meeting_type
            ORDER BY count DESC
        """).fetchall()
        return [{"type": type_labels.get(r["meeting_type"], f"Type {r['meeting_type']}"),
                 "type_id": r["meeting_type"],
                 "count": r["count"]} for r in rows]

    def get_stats_by_account(self) -> list[dict]:
        """Get stats grouped by account."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT account_id,
                   COUNT(DISTINCT meeting_id) as meeting_count,
                   COUNT(*) as recording_count,
                   COALESCE(SUM(file_size), 0) as total_size,
                   COALESCE(SUM(DISTINCT duration_minutes), 0) as total_minutes
            FROM recordings
            GROUP BY account_id
        """).fetchall()
        return [dict(r) for r in rows]

    def get_participants_by_meeting(self, meeting_id: str) -> list[dict]:
        """Get participants for a specific meeting."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT participant_name, participant_email, join_time,
                   leave_time, duration_seconds
            FROM meeting_participants
            WHERE meeting_id = ?
            ORDER BY join_time
        """, (meeting_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_participant_summary(self, from_date: str, to_date: str) -> list[dict]:
        """Get participant attendance summary across meetings in date range."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT mp.participant_name, mp.participant_email,
                   COUNT(DISTINCT mp.meeting_id) as meetings_attended,
                   COALESCE(SUM(mp.duration_seconds), 0) as total_seconds
            FROM meeting_participants mp
            JOIN recordings r ON mp.meeting_id = r.meeting_id
            WHERE DATE(r.recording_start) >= ? AND DATE(r.recording_start) <= ?
            GROUP BY mp.participant_email, mp.participant_name
            ORDER BY meetings_attended DESC
        """, (from_date, to_date)).fetchall()
        return [dict(r) for r in rows]

    # --- Export ---

    def export_meetings_csv(self, from_date: str, to_date: str,
                            account_id: Optional[str] = None) -> str:
        """Export meeting data as CSV string."""
        meetings = self.get_meetings_by_date_range(from_date, to_date, account_id)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Meeting Topic", "Date", "Duration (min)", "Host",
                         "Files", "Total Size (bytes)", "Downloaded", "Account ID"])
        for m in meetings:
            writer.writerow([
                m["meeting_topic"],
                m["recording_start"][:10] if m["recording_start"] else "",
                m["duration_minutes"] or "",
                m["host_email"],
                m["file_count"],
                m["total_size"] or 0,
                "Yes" if m["downloaded"] else "No",
                m["account_id"],
            ])
        return output.getvalue()

    def export_meetings_json(self, from_date: str, to_date: str,
                             account_id: Optional[str] = None) -> list[dict]:
        """Export meeting data as list of dicts."""
        return self.get_meetings_by_date_range(from_date, to_date, account_id)

    def export_monthly_rollup_csv(self, from_date: str, to_date: str) -> str:
        """Export monthly aggregated stats as CSV."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT
                strftime('%Y-%m', recording_start) as month,
                COUNT(DISTINCT meeting_id) as meetings,
                COUNT(*) as recordings,
                COALESCE(SUM(DISTINCT duration_minutes), 0) as total_minutes,
                COALESCE(SUM(file_size), 0) as total_size,
                COUNT(CASE WHEN download_time IS NOT NULL THEN 1 END) as downloaded
            FROM recordings
            WHERE DATE(recording_start) >= ? AND DATE(recording_start) <= ?
            GROUP BY strftime('%Y-%m', recording_start)
            ORDER BY month
        """, (from_date, to_date)).fetchall()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Month", "Meetings", "Recordings", "Total Minutes",
                         "Total Size (bytes)", "Downloaded"])
        for r in rows:
            writer.writerow([r["month"], r["meetings"], r["recordings"],
                             r["total_minutes"], r["total_size"], r["downloaded"]])
        return output.getvalue()

    def export_participants_csv(self, from_date: str, to_date: str) -> str:
        """Export participant attendance as CSV."""
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT r.meeting_topic, DATE(r.recording_start) as meeting_date,
                   mp.participant_name, mp.participant_email,
                   mp.join_time, mp.leave_time, mp.duration_seconds
            FROM meeting_participants mp
            JOIN recordings r ON mp.meeting_id = r.meeting_id
            WHERE DATE(r.recording_start) >= ? AND DATE(r.recording_start) <= ?
            ORDER BY r.recording_start, mp.join_time
        """, (from_date, to_date)).fetchall()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Meeting Topic", "Date", "Participant Name",
                         "Email", "Join Time", "Leave Time", "Duration (seconds)"])
        for r in rows:
            writer.writerow([r["meeting_topic"], r["meeting_date"],
                             r["participant_name"], r["participant_email"],
                             r["join_time"], r["leave_time"], r["duration_seconds"]])
        return output.getvalue()
