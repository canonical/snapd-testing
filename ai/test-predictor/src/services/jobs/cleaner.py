import requests
from flask import Flask, jsonify

from common import config
from common.utils import setup_logging

logger = setup_logging("cleaner-server")
app = Flask(__name__)
TRAINER_INTERNAL_URL = (
    f"http://{config.SERVER_HOST}:{config.TRAINER_PORT}/internal/maintenance"
)

def request_cleanup_and_full_refresh():
    try:
        response = requests.post(TRAINER_INTERNAL_URL, timeout=(3, 3600))
    except requests.RequestException as error:
        logger.error("Could not reach trainer for cleanup and full refresh: %s", error)
        return False

    if response.status_code != 200:
        logger.error(
            "Trainer cleanup and full refresh failed with HTTP %d: %s",
            response.status_code,
            response.text,
        )
        return False
    return True

@app.route('/internal/cleanup', methods=['POST'])
def trigger_cleanup():
    """Trigger the trainer's coordinated cleanup and full refresh."""
    success = request_cleanup_and_full_refresh()
    if success:
        return jsonify({
            "status": "success",
            "message": "Cleanup and full refresh completed",
        }), 200
    return jsonify({"status": "error"}), 500

if __name__ == "__main__":
    app.run(host=config.SERVER_HOST, port=config.CLEANER_PORT, threaded=True)
