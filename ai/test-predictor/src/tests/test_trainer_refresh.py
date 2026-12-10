import threading
import unittest
from unittest.mock import MagicMock, patch

from services.jobs import trainer


class TestTrainerRefresh(unittest.TestCase):
    def test_incremental_refresh_merges_only_new_files(self):
        cache = MagicMock()
        cache.load_snapshot.return_value = True

        with (
            patch.object(
                trainer,
                "process_pending_results",
                return_value=[("new.json", "new.ts")],
            ),
            patch.object(trainer, "SystemStateCache", return_value=cache),
            patch.object(trainer.threading, "Thread"),
        ):
            self.assertTrue(trainer.perform_incremental_refresh())

        cache.prime_files.assert_called_once_with(["new.ts"])
        cache.prime_from_disk.assert_not_called()
        cache.save_snapshot.assert_called_once()

    def test_daily_refresh_cleans_before_rebuilding_cache(self):
        events = []
        cache = MagicMock()
        cache.save_snapshot.return_value = True
        stats_snapshot = MagicMock(return_value=True)

        with (
            patch.object(
                trainer,
                "process_pending_results",
                side_effect=lambda: events.append("process") or [],
            ),
            patch.object(
                trainer, "cleanup_and_restore", side_effect=lambda: events.append("cleanup")
            ),
            patch.object(trainer, "SystemStateCache", return_value=cache),
            patch.object(
                cache, "prime_from_disk", side_effect=lambda _path: events.append("rebuild")
            ),
            patch.object(trainer, "build_stats_snapshot", stats_snapshot),
            patch.object(trainer.threading, "Thread"),
        ):
            self.assertTrue(trainer.perform_cleanup_and_full_refresh())

        self.assertEqual(events, ["process", "cleanup", "rebuild"])
        stats_snapshot.assert_called_once()

    def test_incremental_refresh_waits_for_daily_refresh_lock(self):
        entered = threading.Event()
        trainer.refresh_lock.acquire()
        worker = threading.Thread(target=trainer.perform_incremental_refresh)
        try:
            with (
                patch.object(
                    trainer, "process_pending_results", side_effect=lambda: entered.set() or []
                ),
                patch.object(trainer, "SystemStateCache") as cache_factory,
                patch.object(trainer.threading, "Thread"),
            ):
                cache_factory.return_value.load_snapshot.return_value = True
                worker.start()
                self.assertFalse(entered.wait(0.1))
                trainer.refresh_lock.release()
                self.assertTrue(entered.wait(2))
                worker.join(timeout=2)
                self.assertFalse(worker.is_alive())
        finally:
            if trainer.refresh_lock.locked():
                trainer.refresh_lock.release()


if __name__ == "__main__":
    unittest.main()
