
import glob
import gc
import requests
import os
import threading

from flask import Flask, jsonify
from apscheduler.schedulers.background import BackgroundScheduler

from common import config
from common.utils import setup_logging
from common.cache import SystemStateCache
from common.processor import process_results
from common.stats import build_stats_snapshot
from common.cleaner import cleanup_and_restore

logger = setup_logging("trainer-server")
app = Flask(__name__)

refresh_lock = threading.Lock()

def process_pending_results():
    json_pattern = os.path.join(config.RESULTS_DIR, "*.json")
    json_files = sorted(glob.glob(json_pattern))
    if not json_files:
        return []
    logger.info("Processing %d new JSON results...", len(json_files))
    return process_results(json_files, config.TS_DIR, delete_sources=False)

def acknowledge_processed_results(processed_results):
    for json_path, _ts_path in processed_results:
        try:
            os.remove(json_path)
        except FileNotFoundError:
            continue
        except OSError as error:
            logger.error("Could not remove processed source %s: %s", json_path, error)

def perform_incremental_refresh():
    """Merge newly transformed results into the existing cache snapshot."""
    refresh_lock.acquire()
    try:
        processed_results = process_pending_results()
        new_ts_files = [ts_path for _json_path, ts_path in processed_results]
        cache = SystemStateCache()

        if cache.load_snapshot():
            if not new_ts_files:
                logger.info("No new transformed results; incremental refresh skipped.")
                return True
            cache.prime_files(new_ts_files)
        else:
            logger.info("No compatible snapshot found; priming cache from all results.")
            cache.prime_from_disk(config.TS_DIR)

        if not cache.save_snapshot():
            logger.error("Failed to save incrementally updated cache snapshot.")
            return False
        acknowledge_processed_results(processed_results)

        del cache
        threading.Thread(target=notify_predictor, daemon=True).start()
        return True
    except Exception as e:
        logger.error(f"Incremental cache refresh failed: {e}", exc_info=True)
        return False
    finally:
        refresh_lock.release()

def perform_cleanup_and_full_refresh():
    """Clean expired data and rebuild cache and stats snapshots from disk."""
    refresh_lock.acquire()
    try:
        processed_results = process_pending_results()
        cleanup_and_restore()

        cache = SystemStateCache()
        cache.prime_from_disk(config.TS_DIR)
        if not cache.save_snapshot():
            logger.error("Failed to save rebuilt cache snapshot.")
            return False
        del cache
        gc.collect()

        snapshot_path = os.path.join(config.MODEL_DIR, config.STATS_SNAPSHOT)
        if not build_stats_snapshot(
            config.TS_DIR, config.ARCHIVE_DIR, snapshot_path
        ):
            logger.error("Failed to save rebuilt stats snapshot.")
            return False

        acknowledge_processed_results(processed_results)
        threading.Thread(target=notify_predictor, daemon=True).start()
        return True
    except Exception as e:
        logger.error(f"Cleanup and full refresh failed: {e}", exc_info=True)
        return False
    finally:
        refresh_lock.release()

def notify_predictor():
    logger.info("Notifying Predictor...")
    try:
        predictor_url = f"http://{config.SERVER_HOST}:{config.PREDICTOR_PORT}/internal/reload"
        resp = requests.post(predictor_url, json=None, timeout=(3, 10))
        if resp.status_code == 200:
            logger.info("Predictor successfully reloaded the cache.")
        else:
            logger.warning("Predictor acknowledged but failed to reload.")
    except Exception as e:
        logger.error(f"Could not reach Predictor to trigger reload: {e}")

@app.route('/internal/train', methods=['POST'])
def trigger_cache_refresh():
    success = perform_incremental_refresh()
    if success:
        return jsonify({"status": "success"}), 200
    return jsonify({"status": "failed"}), 500

@app.route('/internal/maintenance', methods=['POST'])
def trigger_cleanup_and_full_refresh():
    success = perform_cleanup_and_full_refresh()
    if success:
        return jsonify({"status": "success"}), 200
    return jsonify({"status": "failed"}), 500

@app.route('/internal/status', methods=['GET'])
def get_internal_status():
    return jsonify({
        "refresh_active": refresh_lock.locked(),
        "last_refresh_timestamp": os.path.getmtime(
            os.path.join(config.MODEL_DIR, config.CACHE_SNAPSHOT)
        ) if os.path.exists(os.path.join(config.MODEL_DIR, config.CACHE_SNAPSHOT)) else None
    })

scheduler = BackgroundScheduler(daemon=True)
scheduler.add_job(
    func=perform_incremental_refresh,
    trigger="interval",
    minutes=config.INCREMENTAL_REFRESH_INTERVAL_MINUTES,
    id="incremental_refresh",
    coalesce=True,
    max_instances=1,
)
scheduler.add_job(
    func=perform_cleanup_and_full_refresh,
    trigger="interval",
    hours=config.DAILY_MAINTENANCE_INTERVAL_HOURS,
    id="daily_cleanup_and_full_refresh",
    coalesce=True,
    max_instances=1,
)

if __name__ == "__main__":
    scheduler.start()
    app.run(host=config.SERVER_HOST, port=config.TRAINER_PORT, threaded=True)
