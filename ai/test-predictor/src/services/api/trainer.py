import requests
from flask import Blueprint, jsonify
from common import config
from common.utils import setup_logging

logger = setup_logging("trainer-api")
trainer_bp = Blueprint('trainer', __name__)

# The internal URL of your standalone trainer service
TRAINER_INTERNAL_URL = f"http://{config.SERVER_HOST}:{config.TRAINER_PORT}/internal"

@trainer_bp.route('/train', methods=['POST'])
def manual_train():
    """Process pending results and rebuild the predictor cache."""
    try:
        # The internal service may wait for daily maintenance to finish.
        logger.info("Forwarding cache refresh request to internal service...")
        
        # A timeout means the incremental refresh may still be running.
        resp = requests.post(f"{TRAINER_INTERNAL_URL}/train", timeout=2)
        
        if resp.status_code == 200:
            return jsonify({"status": "success", "message": "Cache refresh triggered"}), 202
        elif resp.status_code == 429:
            return jsonify({"status": "error", "message": "Cache refresh already in progress"}), 429
        else:
            return jsonify({"status": "error", "message": "Internal cache service error"}), 500

    except requests.exceptions.Timeout:
        # If the trainer starts immediately, it might not respond in 2s
        # In this specific architecture, a timeout often means it started!
        return jsonify({"status": "success", "message": "Cache refresh initiated (ack)"}), 202
    except Exception as e:
        logger.error(f"Failed to reach internal trainer: {e}")
        return jsonify({"status": "error", "message": "Cache service unreachable"}), 503

@trainer_bp.route('/status', methods=['GET'])
def get_status():
    """Fetch the current cache refresh state."""
    try:
        resp = requests.get(f"{TRAINER_INTERNAL_URL}/status", timeout=5)
        return jsonify(resp.json()), 200
    except Exception as e:
        logger.error(f"Failed to get status from internal trainer: {e}")
        return jsonify({"error": "Cache service unreachable"}), 503

__all__ = ["trainer_bp"]

