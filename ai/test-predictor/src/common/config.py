import os

# Directories & Filenames Settings

STATE_DIR = os.environ.get('TEST_PREDICTOR_STATE_DIR', '').strip()


def state_path(relative_path):
    return os.path.join(STATE_DIR, relative_path) if STATE_DIR else relative_path


RESULTS_DIR = state_path('data/results')
ARCHIVE_DIR = state_path('data/archive')
TS_DIR = state_path('data/ts')
LOGS_DIR = state_path('logs')
MODEL_DIR = state_path('model')

# This file stores the "Memory" of all historical contexts for auditing and future analysis.
HISTORY_LOG = 'history_audit.jsonl'
# Cache snapshots used by the predictor and dependency analysis.
CACHE_SNAPSHOT = "cache_snapshot.pkl"
DEPENDENCY_CACHE_SNAPSHOT = "dependency_cache_snapshot.pkl"
STATS_SNAPSHOT = "stats_snapshot.sqlite3"

# Data Settings

# How many historical results the probabilistic predictor retains per test.
CACHE_HISTORY_SIZE = 25
# Number of results in the newest history partitions. The final partition
# contains every older result that remains.
PREDICTION_PART_SIZES = (3, 3, 4)
# Total probability weight for the three bounded partitions and the final
# unbounded partition, ordered from newest to oldest.
PREDICTION_PART_WEIGHTS = (0.50, 0.30, 0.15, 0.05)
# Columns required by transformed result files.
MANDATORY_TS_COLUMNS = [ 
    'runid',
    'job_id',
    'run_id',
    'instance',
    'start',
    'duration_ms',
    'scenario',
    'attempt',
    'verb',
    'level',
    'backend',
    'system',
    'name',
    'success'
]
# Number of newest entries considered per PR; 0 disables the limit.
PR_RUNS_LIMIT = 2

# Prediction Settings

PREDICTION_MODEL_PROBABILISTIC = "probabilistic"
PREDICTION_MODEL = PREDICTION_MODEL_PROBABILISTIC

# API Settings

INCREMENTAL_REFRESH_INTERVAL_MINUTES = 30
DAILY_MAINTENANCE_INTERVAL_HOURS = 24
DEPENDENCY_CACHE_TTL_HOURS = 2
DEFAULT_SCENARIO = "generic"
DEFAULT_ATTEMPT = 1
DEFAULT_AUDIT = False

# Cleaner Settings

FILE_RETENTION_DAYS = 14

# Server Settings

API_HOST = '127.0.0.1'
SERVER_HOST = '127.0.0.1'
# Ports can be overridden via env vars so an isolated instance (e.g. an
# end-to-end smoke test) can run alongside a live deployment without clashing.
API_PORT = int(os.environ.get('TEST_PREDICTOR_API_PORT', '5000'))
PREDICTOR_PORT = int(os.environ.get('TEST_PREDICTOR_PREDICTOR_PORT', '5001'))
TRAINER_PORT = int(os.environ.get('TEST_PREDICTOR_TRAINER_PORT', '5002'))
CLEANER_PORT = int(os.environ.get('TEST_PREDICTOR_CLEANER_PORT', '5003'))
DEPENDENCY_PORT = int(os.environ.get('TEST_PREDICTOR_DEPENDENCY_PORT', '5004'))
