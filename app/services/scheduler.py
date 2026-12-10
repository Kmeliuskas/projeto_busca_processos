from datetime import datetime
import logging
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.services.scanner import run_scan

logger = logging.getLogger(__name__)

JOB_ID = "periodic_vacancy_scan"


class SchedulerManager:
    """Gerencia o agendador de varreduras periódicas."""

    def __init__(self):
        self.scheduler = AsyncIOScheduler(timezone="UTC")
        self._started = False

    def start(self, interval_minutes: int) -> None:
        if not self._started:
            self.scheduler.add_job(
                run_scan,
                trigger=IntervalTrigger(minutes=max(1, interval_minutes)),
                id=JOB_ID,
                replace_existing=True,
                kwargs={"trigger": "scheduled"},
                max_instances=1,
            )
            self.scheduler.start()
            self._started = True
            logger.info("Agendador iniciado (intervalo=%s min)", interval_minutes)

    def reschedule(self, interval_minutes: int) -> None:
        if not self._started:
            return
        self.scheduler.reschedule_job(
            JOB_ID,
            trigger=IntervalTrigger(minutes=max(1, interval_minutes)),
        )
        logger.info("Intervalo de varredura atualizado para %s min", interval_minutes)

    def next_run_at(self) -> Optional[datetime]:
        if not self._started:
            return None
        job = self.scheduler.get_job(JOB_ID)
        return job.next_run_time if job else None

    def shutdown(self) -> None:
        if self._started:
            self.scheduler.shutdown(wait=False)
            self._started = False


scheduler_manager = SchedulerManager()
