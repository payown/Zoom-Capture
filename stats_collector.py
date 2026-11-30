"""Collects additional statistics from Zoom API (participant data, etc.)."""

import logging
import time

from zoom_api import ZoomClient
from stats_manager import StatsManager

logger = logging.getLogger(__name__)


class StatsCollector:
    """Orchestrates collection of participant data and other stats from Zoom.

    This is separate from the recording download flow and handles
    data that requires additional API scopes.
    """

    # Delay between participant API calls to respect rate limits
    RATE_LIMIT_DELAY = 0.2

    def __init__(
        self,
        zoom_client: ZoomClient,
        stats_manager: StatsManager,
        account_id: str | None = None,
    ):
        self._client = zoom_client
        self._stats = stats_manager
        self._account_id = account_id

    def collect_meeting_participants(self, meeting_id: str) -> int:
        """Collect and store participant data for a single meeting.

        Returns the number of participants found.
        """
        if self._account_id and self._stats.participants_collected(
            self._account_id, meeting_id
        ):
            return 0
        if not self._stats.may_collect_participants(self._account_id, meeting_id):
            return 0
        participants = self._client.get_meeting_participants(meeting_id)
        recorded = self._stats.record_participants(
            meeting_id, participants, account_id=self._account_id
        )
        return 0 if recorded is False else len(participants)

    def collect_participants_for_meetings(self, meeting_ids: list[str]) -> int:
        """Collect participants for multiple meetings.

        Returns total number of participants collected.
        """
        total = 0
        for i, meeting_id in enumerate(meeting_ids):
            count = self.collect_meeting_participants(meeting_id)
            total += count
            if i < len(meeting_ids) - 1:
                time.sleep(self.RATE_LIMIT_DELAY)
        logger.info(
            "Collected %d participants across %d meetings", total, len(meeting_ids)
        )
        return total
