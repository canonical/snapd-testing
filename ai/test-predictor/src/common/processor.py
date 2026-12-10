import os, json, re, secrets
import pandas as pd

from common import config
from common.utils import setup_logging

logger = setup_logging("data-processor")

def _extract_scenario(filename):
    match = re.search(r"scenario_([a-zA-Z0-9-]+)", filename)
    return match.group(1) if match else config.DEFAULT_SCENARIO

def _extract_attempt(filename):
    match = re.search(r"attempt_(\d+)", filename)
    return int(match.group(1)) if match else config.DEFAULT_ATTEMPT

def extract_github_ids(filename):
    match = re.search(r"results_job_(\d+)_run_(\d+)", filename)
    if not match:
        raise ValueError(f"Cannot extract job_id and run_id from filename: {filename}")
    return int(match.group(1)), int(match.group(2))


def extract_pr(filename):
    match = re.search(r"_pr_(\d+)(?:_|\.)", filename)
    return int(match.group(1)) if match else None


def select_recent_pr_runs(file_paths, runs_limit=None):
    """Keep the newest file entries for each PR."""
    limit = config.PR_RUNS_LIMIT if runs_limit is None else int(runs_limit)
    if limit <= 0:
        return list(file_paths)

    parsed = []
    entries_by_pr = {}
    for path in file_paths:
        filename = os.path.basename(path)
        match = re.search(r"results_job_\d+_run_(\d+)_pr_(\d+)(?:_|\.)", filename)
        if not match:
            parsed.append((path, None, None))
            continue

        run_id = int(match.group(1))
        pr = int(match.group(2))
        parsed.append((path, pr, run_id))
        entries_by_pr.setdefault(pr, []).append((path, run_id))

    selected_paths_by_pr = {}
    for pr, entries in entries_by_pr.items():
        ranked_entries = sorted(entries, key=lambda item: (-item[1], item[0]))
        selected_paths_by_pr[pr] = {path for path, _ in ranked_entries[:limit]}

    return [
        path
        for path, pr, run_id in parsed
        if pr is None or path in selected_paths_by_pr[pr]
    ]


def get_files_for_attempt(file_paths, attempt, extension="ts"):
    """Return only files whose name ends with `_attempt_<n>.<extension>`."""
    target_attempt = int(attempt)
    ext = extension.lstrip('.').lower()

    matched = []
    for path in file_paths:
        filename = os.path.basename(path)
        if ext and not filename.lower().endswith(f".{ext}"):
            continue
        if _extract_attempt(filename) == target_attempt:
            matched.append(path)

    return matched

def _clean_and_transform_data(raw_data, scenario, attempt, job_id, run_id):
    """
    Core logic to transform raw JSON items into the specific TS format.
    """
    batch_id = secrets.token_hex(4)

    if 'items' not in raw_data:
        logger.error("Invalid data format: 'items' key missing")
        raise ValueError("Invalid data format: 'items' key missing")

    df = pd.DataFrame(raw_data['items'])

    # CLEANING
    df = df.replace(r'^\s*$', pd.NA, regex=True)

    # Ensure name and variant are treated as strings to avoid errors
    df['name'] = df['name'].fillna('').astype(str)
    df['variant'] = df['variant'].fillna('').astype(str)

    # --- NEW VARIANT CONCATENATION LOGIC ---
    # Combine name and variant only if variant is not empty
    df['name'] = df.apply(
        lambda x: f"{x['name']}:{x['variant']}" if x['variant'] else x['name'], 
        axis=1
    )

    df = df.dropna(subset=['instance', 'start', 'end', 'verb', 'name'])
    df = df[df['verb'] != 'checking'].copy()
    
    # METADATA
    df['runid'] = batch_id
    df['job_id'] = job_id
    df['run_id'] = run_id
    df['scenario'] = scenario 
    df['attempt'] = attempt

    # FILTER
    if 'aborted' in df.columns:
        df = df[df['aborted'] == False].copy()
        logger.info(f"Filtered out aborted items. Remaining items: {len(df)}")

    # TIME PROCESSING
    start_dt = pd.to_datetime(df['start'])
    end_dt = pd.to_datetime(df['end'])
    df['duration_ms'] = ((end_dt - start_dt).dt.total_seconds() * 1000).round(0).astype(int)

    # DATA TYPES
    if 'success' in df.columns:
        df['success'] = df['success'].astype(int)

    # SORTING
    df['start_dt'] = start_dt 
    df = df.sort_values(by=['instance', 'start_dt'])

    # MANDATORY COLUMN VALIDATION
    missing_cols = [col for col in config.MANDATORY_TS_COLUMNS if col not in df.columns]
    if missing_cols:
        logger.error(f"Missing mandatory columns: {missing_cols}")
        raise ValueError(f"DataFrame is missing required columns: {missing_cols}")

    # FINAL COLUMN ORDER
    final_cols = [c for c in config.MANDATORY_TS_COLUMNS if c in df.columns]
    df = df[final_cols]

    # DROP ANY ROWS WITH MISSING VALUES IN FINAL COLUMNS (after all transformations)
    df = df.dropna()

    logger.info(f"Transformed data for run_id={run_id} with {len(df)} items and columns: {final_cols}")
    return df[final_cols], batch_id


def _extract_aborted_data(raw_data, scenario, attempt, job_id, run_id):
    """Return aborted source rows with ingestion metadata for CSV archival."""
    aborted = pd.DataFrame(raw_data.get('items', []))
    if aborted.empty or 'aborted' not in aborted.columns:
        return pd.DataFrame()

    aborted = aborted[
        aborted['aborted'].astype(str).str.strip().str.lower() == 'true'
    ].copy()
    if aborted.empty:
        return aborted

    aborted['job_id'] = job_id
    aborted['run_id'] = run_id
    aborted['scenario'] = scenario
    aborted['attempt'] = attempt
    return aborted


def process_results(json_files, ts_dir, archive_dir=None, delete_sources=True):
    """The heavy lifting: Convert -> Train -> Archive"""
    archive_dir = archive_dir or config.ARCHIVE_DIR
    logger.info(f"Processing batch of {len(json_files)} files...")
    
    ts_batch_paths = []
    # Conversion
    for json_path in json_files:
        filename = os.path.basename(json_path)
        ts_path = os.path.join(ts_dir, filename.replace(".json", ".ts"))
        transformed = False
        
        try:
            attempt = _extract_attempt(filename)
            scenario = _extract_scenario(filename)
            job_id, run_id = extract_github_ids(filename)
            with open(json_path, 'r') as f:
                raw_data = json.load(f)
                df, _ = _clean_and_transform_data(
                    raw_data, scenario, attempt, job_id, run_id
                )
                aborted = _extract_aborted_data(
                    raw_data, scenario, attempt, job_id, run_id
                )

            # Save the valid TS file
            df.to_csv(ts_path, index=False)
            transformed = True
            archive_path = os.path.join(
                archive_dir, filename.replace(".json", ".csv")
            )
            if not aborted.empty:
                os.makedirs(archive_dir, exist_ok=True)
                aborted.to_csv(archive_path, index=False)
            elif os.path.exists(archive_path):
                os.remove(archive_path)
            logger.info(
                f"Successfully processed {filename}; archived {len(aborted)} aborted items"
            )
            ts_batch_paths.append((json_path, ts_path))

        except Exception as e:
            logger.warning(f"Skip {filename}: {e}")

        finally:
            # Keep successful sources until their cache update has been saved.
            if os.path.exists(json_path) and (delete_sources or not transformed):
                os.remove(json_path)
                logger.debug(f"Removed source file: {filename}")

    return ts_batch_paths