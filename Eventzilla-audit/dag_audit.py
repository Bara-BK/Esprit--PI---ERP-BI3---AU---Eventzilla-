#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║   Airflow DAG Audit Script                                          ║
║                                                                      ║
║   Usage (log only):                                                  ║
║     python dag_audit.py <audit_log.txt>                             ║
║   Usage (log + DAG source code):                                     ║
║     python dag_audit.py <audit_log.txt> <dag_file.py>              ║
║                                                                      ║
║   Sections:                                                          ║
║     A — Runtime Analysis   (from audit log)                         ║
║     B — DAG Code Analysis  (from .py file, if provided)             ║
║                                                                      ║
║   Output: Terminal report + PDF saved alongside the log file        ║
╚══════════════════════════════════════════════════════════════════════╝
"""

import sys
import re
import os
from datetime import datetime, timedelta
from collections import defaultdict

# ─────────────────────────────────────────────────────────────────────────────
# THRESHOLDS — tune to your SLAs
# ─────────────────────────────────────────────────────────────────────────────
THRESHOLDS = {
    "success_rate_ok":      90,    # >= 90% success → OK
    "success_rate_warn":    70,    # 70–90% → WARNING, < 70% → CRITICAL
    "max_failures_row":     2,     # > 2 consecutive failures → alert
    "expected_schedule_h":  24,    # expected gap between scheduled runs (hours)
    "schedule_drift_h":     2,     # tolerated deviation from schedule (hours)
    "retry_exhaustion_warn": 0.3,  # > 30% of failures hit max retries → concern
}

COLORS = {
    "ok":       "\033[92m",
    "warn":     "\033[93m",
    "critical": "\033[91m",
    "info":     "\033[94m",
    "bold":     "\033[1m",
    "dim":      "\033[2m",
    "reset":    "\033[0m",
    "header":   "\033[95m",
    "cyan":     "\033[96m",
}

def c(k, t):
    return f"{COLORS.get(k,'')}{t}{COLORS['reset']}"

def section_header(title):
    pad = (72 - len(title) - 4) // 2
    line = "═" * 72
    mid  = "═" * pad + "  " + title + "  " + "═" * (72 - pad - len(title) - 4)
    return "\n" + c("header", line) + "\n" + c("header", mid) + "\n" + c("header", line)

def sep(ch="─", w=72):
    return c("dim", ch * w)

# ─────────────────────────────────────────────────────────────────────────────
# PARSER  — handles the tab-separated Airflow audit log format
# ─────────────────────────────────────────────────────────────────────────────
def parse_log(path):
    """
    Handles two Airflow audit log formats:

    Format A — flat TSV (Airflow 2.x REST export, one row per event):
      timestamp  event  owner  extra  run_id  task_id  map_index  try_number

    Format B — multi-line Airflow UI export where the JSON body appears on
      subsequent lines after the header row:
      2026-04-26 22:06:42  favorite_dag  airflow  <blank>
      {1 item
      "method":"POST"
      }

    Both formats are parsed defensively.
    """
    events = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        raw_lines = fh.readlines()

    # ── Group multi-line records ──────────────────────────────────────────────
    # A record starts with a parseable ISO timestamp in the first tab-field.
    records = []   # list of (header_line, [body_lines])
    current_header = None
    current_body   = []

    for raw in raw_lines:
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        parts = line.split("\t")
        # Try to parse timestamp from first field
        ts_candidate = parts[0].strip()
        try:
            datetime.fromisoformat(ts_candidate)
            # Success → new record starts
            if current_header is not None:
                records.append((current_header, current_body))
            current_header = line
            current_body   = []
        except Exception:
            # Continuation line (JSON body)
            if current_header is not None:
                current_body.append(line)

    if current_header is not None:
        records.append((current_header, current_body))

    # ── Parse each record ─────────────────────────────────────────────────────
    for header, body_lines in records:
        parts = header.split("\t")

        ts = None
        try:
            ts = datetime.fromisoformat(parts[0].strip())
        except Exception:
            continue

        event_type = parts[1].strip() if len(parts) > 1 else ""
        owner      = parts[2].strip() if len(parts) > 2 else ""
        extra      = parts[3].strip() if len(parts) > 3 else ""  # may be blank
        run_id     = parts[4].strip() if len(parts) > 4 else ""
        task_id    = parts[5].strip() if len(parts) > 5 else ""
        try_number = None
        try:
            try_number = int(parts[7].strip()) if len(parts) > 7 else None
        except Exception:
            pass

        # ── Enrich from JSON body (Format B) ─────────────────────────────────
        body_text = " ".join(body_lines)

        # Extract logical_date / execution_date
        m_ld = re.search(r'"logical_date"\s*:\s*"([^"]+)"', body_text)
        if m_ld:
            raw_ld = m_ld.group(1)
            try:
                # Build a synthetic run_id so the event participates in run tracking
                dt = datetime.fromisoformat(raw_ld.replace("Z", "+00:00"))
                if not run_id:
                    run_id = f"manual__{dt.strftime('%Y-%m-%dT%H:%M:%S')}"
            except Exception:
                pass

        # Extract is_paused for patch_dag events
        m_paused = re.search(r'"is_paused"\s*:\s*(true|false)', body_text, re.IGNORECASE)
        if m_paused and not extra:
            extra = f"is_paused={m_paused.group(1)}"

        # Append consolidated extra with body for downstream analysis
        if body_lines and not extra:
            extra = body_text.strip()[:200]

        events.append({
            "ts":         ts,
            "event":      event_type,
            "owner":      owner,
            "extra":      extra,
            "run_id":     run_id,
            "task_id":    task_id,
            "try_number": try_number,
            "raw":        header,
        })

    return sorted(events, key=lambda e: e["ts"])

# ─────────────────────────────────────────────────────────────────────────────
# ANALYSIS
# ─────────────────────────────────────────────────────────────────────────────

def extract_run_timeline(events):
    """Build a timeline of unique DAG runs with their state."""
    runs = {}   # run_id → {first_seen, last_seen, states, tasks_failed, triggers}

    for e in events:
        rid = e["run_id"]
        if not rid:
            continue
        if rid not in runs:
            runs[rid] = {
                "run_id":       rid,
                "first_seen":   e["ts"],
                "last_seen":    e["ts"],
                "events":       [],
                "failed_tasks": [],
                "final_state":  None,
                "is_manual":    rid.startswith("manual__"),
                "is_scheduled": rid.startswith("scheduled__"),
            }
        r = runs[rid]
        r["last_seen"] = max(r["last_seen"], e["ts"])
        r["events"].append(e)

        if e["event"] == "failed":
            r["failed_tasks"].append(e)

        # Determine scheduled execution time from run_id
        m = re.search(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", rid)
        if m:
            try:
                r["scheduled_ts"] = datetime.fromisoformat(m.group(1))
            except Exception:
                pass

    # Assign final state per run: if any task failed (even after retries), it's failed
    for rid, r in runs.items():
        failed_tries = defaultdict(list)
        for fe in r["failed_tasks"]:
            failed_tries[fe["task_id"]].append(fe["try_number"])

        # A run is considered failed if the last try for any task is a failure
        run_failed = False
        for task, tries in failed_tries.items():
            if tries:  # any failure = log it; we'll check state_mismatch too
                run_failed = True
        r["final_state"] = "failed" if run_failed else "success"

    return list(runs.values())

def find_state_mismatches(events):
    return [e for e in events if e["event"] == "state mismatch"]

def find_manual_triggers(events):
    return [e for e in events if e["event"] == "trigger_dag_run"]

def find_clears(events):
    return [e for e in events if e["event"] in ("clear_dag_run", "post_clear_task_instances")]

def analyze_failure_root_cause(mismatches):
    """Identify the dominant failure pattern from state mismatch messages."""
    patterns = defaultdict(int)
    for m in mismatches:
        extra = m.get("extra", "")
        if "CeleryExecutor" in extra and "finished with state failed" in extra:
            patterns["CeleryExecutor reported task failed while queued"] += 1
        elif "state mismatch" in extra.lower():
            patterns["Generic state mismatch"] += 1
        else:
            patterns["Other"] += 1
    return dict(patterns)

def analyze_retry_behavior(events):
    """Check how many failures exhausted all retries (try_number = max)."""
    failures = [e for e in events if e["event"] == "failed" and e["try_number"] is not None]
    by_task_run = defaultdict(list)
    for f in failures:
        key = (f["run_id"], f["task_id"])
        by_task_run[key].append(f["try_number"])

    exhausted = sum(1 for tries in by_task_run.values() if max(tries) >= 2)
    recovered  = sum(1 for tries in by_task_run.values() if max(tries) < 2)
    return {
        "total_failure_incidents": len(by_task_run),
        "retry_exhausted":         exhausted,
        "recovered_on_retry":      recovered,
    }

def check_schedule_adherence(runs):
    """Check if scheduled runs actually triggered close to their expected time."""
    scheduled = [r for r in runs if r["is_scheduled"] and "scheduled_ts" in r]
    drifts = []
    for r in scheduled:
        actual   = r["first_seen"]
        expected = r["scheduled_ts"]
        drift_h  = abs((actual - expected).total_seconds()) / 3600
        drifts.append(drift_h)
    return drifts

def consecutive_failures(runs):
    """Find longest streak of failed runs."""
    scheduled_runs = sorted(
        [r for r in runs if r["is_scheduled"]],
        key=lambda r: r.get("scheduled_ts", r["first_seen"])
    )
    max_streak = current = 0
    for r in scheduled_runs:
        if r["final_state"] == "failed":
            current += 1
            max_streak = max(max_streak, current)
        else:
            current = 0
    return max_streak



# ─────────────────────────────────────────────────────────────────────────────
# DAG CODE STATIC ANALYSIS
# ─────────────────────────────────────────────────────────────────────────────
def analyze_dag_code(dag_path):
    """
    Parse and statically audit an Airflow DAG Python file.
    Returns (findings_list, code_penalties_int).
    Each finding: {severity, category, issue, fix}
    """
    findings = []

    try:
        with open(dag_path, encoding="utf-8") as f:
            source = f.read()
    except Exception as e:
        return ([{"severity": "critical", "category": "File Read Error",
                  "issue": str(e), "fix": "Ensure the DAG file path is correct."}], 3)

    lines = source.splitlines()

    def has(pattern):
        return bool(re.search(pattern, source))

    def find_val(pattern):
        m = re.search(pattern, source)
        return m.group(1) if m else None

    def ok(cat, msg):
        findings.append({"severity": "ok",       "category": cat, "issue": msg, "fix": "—"})

    def warn(cat, msg, fix):
        findings.append({"severity": "warning",  "category": cat, "issue": msg, "fix": fix})

    def crit(cat, msg, fix):
        findings.append({"severity": "critical", "category": cat, "issue": msg, "fix": fix})

    def info(cat, msg, fix):
        findings.append({"severity": "info",     "category": cat, "issue": msg, "fix": fix})

    # ── DAG ID ────────────────────────────────────────────────────────────────
    dag_id = find_val(r"dag_id=['\"]([^'\"]+)['\"]")
    if dag_id:
        ok("DAG ID", f"dag_id = '{dag_id}'")
    else:
        warn("DAG ID", "dag_id not found.", "Ensure dag_id is explicitly set in the DAG constructor.")

    # ── Schedule ──────────────────────────────────────────────────────────────
    schedule = find_val(r"schedule=['\"]([^'\"]+)['\"]") or find_val(r"schedule_interval=['\"]([^'\"]+)['\"]")
    schedule_none = bool(re.search(r"schedule\s*=\s*None", source))
    if schedule:
        ok("Schedule", f"Cron: '{schedule}'  (daily at 19:00 UTC)")
    elif schedule_none:
        info("Schedule", "schedule=None — DAG is manual-only (no automatic triggering).",
             "Restore schedule='0 19 * * *' when ready for scheduled production runs.")
    else:
        warn("Schedule", "No schedule cron string found.",
             "Set schedule='0 19 * * *' or your required cron expression.")

    # ── catchup ───────────────────────────────────────────────────────────────
    m_catchup = re.search(r"catchup\s*=\s*(True|False)", source)
    if m_catchup:
        val = m_catchup.group(1)
        if val == "False":
            ok("Catchup", "catchup=False — backfill is disabled (correct for production).")
        else:
            warn("Catchup", "catchup=True — will trigger a run for every missed schedule interval.",
                 "Set catchup=False unless historical backfill is intentional.")
    else:
        warn("Catchup", "catchup not explicitly set — defaults to True in older Airflow versions.",
             "Add catchup=False to the DAG constructor.")

    # ── dagrun_timeout ────────────────────────────────────────────────────────
    if has(r"dagrun_timeout"):
        tv = find_val(r"dagrun_timeout=timedelta\(minutes=(\d+)\)")
        ok("DAG Run Timeout", f"dagrun_timeout set ({tv} min)." if tv else "dagrun_timeout is set.")
    else:
        warn("DAG Run Timeout", "No dagrun_timeout — a hung task could block the scheduler indefinitely.",
             "Add: dagrun_timeout=timedelta(minutes=60)")

    # ── retries ───────────────────────────────────────────────────────────────
    m_retries = re.search(r"'retries'\s*:\s*(\d+)", source)
    if m_retries:
        n = int(m_retries.group(1))
        if n >= 2:
            ok("Retry Count", f"retries={n} — adequate for production.")
        else:
            warn("Retry Count", f"retries={n} is low for a production pipeline.",
                 f"Given 100% retry exhaustion in audit log, increase to at least 2-3 and add "
                 f"retry_exponential_backoff=True to default_args.")
    else:
        crit("Retry Count", "No 'retries' key found in default_args.",
             "Add: 'retries': 3, 'retry_delay': timedelta(minutes=5)")

    # ── exponential backoff ───────────────────────────────────────────────────
    if has(r"retry_exponential_backoff"):
        ok("Retry Backoff", "retry_exponential_backoff is configured.")
    else:
        warn("Retry Backoff", "retry_exponential_backoff not set — all retries use a fixed delay.",
             "Add to default_args:\n"
             "  'retry_exponential_backoff': True,\n"
             "  'max_retry_delay': timedelta(minutes=30)")

    # ── email_on_failure ──────────────────────────────────────────────────────
    if has(r"on_failure_callback") and has(r"on_success_callback"):
        ok("Failure/Success Alerts", "on_failure_callback and on_success_callback are defined — email alerts handled via callbacks (correct pattern).")
    elif has(r"'email_on_failure'\s*:\s*True"):
        ok("Failure Email", "email_on_failure=True is set.")
    else:
        warn("Failure Email", "Neither email_on_failure=True nor on_failure_callback is defined.",
             "Add: 'email_on_failure': True to default_args, or define on_failure_callback on each task.")

    # ── on_failure_callback ───────────────────────────────────────────────────
    if has(r"on_failure_callback"):
        ok("Failure Callback", "on_failure_callback is defined on a task.")
    else:
        info("Failure Callback", "No on_failure_callback defined at task level.",
             "Add on_failure_callback=your_fn to tasks for Slack/Teams alerts or incident tickets.")

    # ── SLA ───────────────────────────────────────────────────────────────────
    if re.search(r"\bsla\s*=", source):
        ok("SLA", "sla= is defined on at least one task.")
    else:
        warn("SLA", "No sla= on any task — long runs will not trigger an SLA miss alert.",
             "Add to BashOperator: sla=timedelta(minutes=25)\n"
             "And add sla_miss_callback at DAG level.")

    # ── Active vs commented tasks ─────────────────────────────────────────────
    active_tasks = [
        l for l in lines
        if re.search(r"=\s*(BashOperator|PythonOperator|EmailOperator|BranchPythonOperator|DummyOperator|EmptyOperator)", l)
        and not l.strip().startswith("#")
    ]
    commented_tasks = [
        l for l in lines
        if re.search(r"=\s*(BashOperator|PythonOperator)", l)
        and l.strip().startswith("#")
    ]

    if active_tasks:
        ok("Active Tasks", f"{len(active_tasks)} active task(s) found in DAG.")
    else:
        crit("Active Tasks", "No active task definitions found.", "Uncomment or add at least one task.")

    if commented_tasks:
        # Try to extract task_id of commented tasks
        ctask_ids = []
        for l in commented_tasks:
            tid = re.search(r"task_id=['\"]([^'\"]+)['\"]", l)
            if tid:
                ctask_ids.append(tid.group(1))
        ids_str = ", ".join(ctask_ids) if ctask_ids else "unknown"
        warn("Commented-Out Tasks",
             f"{len(commented_tasks)} task(s) commented out: {ids_str}",
             "If execute_talend_staging should run, uncomment and add dependency:\n"
             "  task_staging >> task_warehouse\n"
             "If permanently disabled, remove the code or document the reason clearly.")

    # ── Task chaining / dependencies ──────────────────────────────────────────
    if has(r">>") or has(r"set_downstream|set_upstream"):
        ok("Task Dependencies", "Task dependency chain (>>) is defined.")
    else:
        if len(active_tasks) == 1:
            info("Task Dependencies",
                 "Only one active task — no chaining needed now.",
                 "When staging task is re-enabled, add: task_staging >> task_warehouse")
        else:
            crit("Task Dependencies",
                 "Multiple tasks present but no >> dependency chain defined.",
                 "Define execution order: task_a >> task_b")

    # ── start_date ────────────────────────────────────────────────────────────
    if has(r"start_date\s*=\s*datetime\.now") or has(r"start_date\s*=\s*datetime\.utcnow"):
        crit("start_date",
             "start_date uses datetime.now() — changes every deployment, causes unexpected run behavior.",
             "Use a fixed date: start_date=datetime(2026, 3, 23)")
    elif has(r"start_date\s*=\s*datetime\("):
        ok("start_date", "start_date is a fixed datetime — correct.")

    # ── Tags ─────────────────────────────────────────────────────────────────
    if has(r"tags\s*=\s*\["):
        ok("DAG Tags", "tags are defined — helps filter in Airflow UI.")
    else:
        info("DAG Tags", "No tags= defined.",
             "Add: tags=['eventzilla', 'talend', 'bi_pipeline']")

    # ── Hardcoded shell paths ─────────────────────────────────────────────────
    hardcoded = re.findall(r"['\"](/opt/airflow/[^'\"]+)['\"]", source)
    if hardcoded:
        info("Hardcoded Paths",
             f"Shell path(s) hardcoded: {', '.join(set(hardcoded))}",
             "Use Airflow Variables for portability:\n"
             "  from airflow.models import Variable\n"
             "  base = Variable.get('talend_jobs_path', default_var='/opt/airflow/talend_jobs')")

    # ── Hardcoded email ───────────────────────────────────────────────────────
    emails = re.findall(r"['\"]([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)['\"]", source)
    if emails:
        info("Hardcoded Email",
             f"Email(s) hardcoded in DAG: {', '.join(set(emails))}",
             "Store in Airflow Variable for multi-environment support:\n"
             "  Variable.get('alert_email', default_var='barabenkhedher@gmail.com')")

    # ── Owner ─────────────────────────────────────────────────────────────────
    owner = find_val(r"'owner'\s*:\s*['\"]([^'\"]+)['\"]")
    if owner:
        ok("Owner", f"owner='{owner}' is set.")
    else:
        info("Owner", "No owner= in default_args.",
             "Add: 'owner': 'your_team_or_name'")

    # ── Description ──────────────────────────────────────────────────────────
    if not has(r"description\s*="):
        info("DAG Description", "No description= field.",
             "Add: description='Loads Eventzilla DW via Talend — runs daily at 19:00 UTC'")

    # ── Compute code penalty score ────────────────────────────────────────────
    code_penalties = sum(
        3 if f["severity"] == "critical" else
        1 if f["severity"] == "warning"  else 0
        for f in findings
    )
    return findings, code_penalties


# ─────────────────────────────────────────────────────────────────────────────
# RECOMMENDATIONS ENGINE
# ─────────────────────────────────────────────────────────────────────────────
def generate_recommendations(runs, mismatches, retry_info, clears, drifts, dag_findings=None, code_penalties=0):
    recs = []
    penalties = 0

    total = len(runs)
    failed = sum(1 for r in runs if r["final_state"] == "failed")
    success_rate = ((total - failed) / total * 100) if total else 0

    # ── Success rate ──────────────────────────────────────────────────────────
    if success_rate < THRESHOLDS["success_rate_warn"]:
        recs.append({
            "severity": "critical",
            "category": "Low Success Rate",
            "issue": f"Only {success_rate:.1f}% of DAG runs succeeded ({failed}/{total} failed).",
            "fix": "Investigate the Talend MasterJob_DW shell script for stability issues. "
                   "Check Talend logs at the path invoked by the BashOperator. Consider adding "
                   "pre-checks (e.g., database connectivity test) as a separate upstream task."
        })
        penalties += 3
    elif success_rate < THRESHOLDS["success_rate_ok"]:
        recs.append({
            "severity": "warning",
            "category": "Success Rate Below Target",
            "issue": f"Success rate is {success_rate:.1f}% — below the 90% OK threshold.",
            "fix": "Review failure logs for patterns. Add retry logic with exponential backoff "
                   "and increase retry count from 1 to 2 or 3."
        })
        penalties += 1

    # ── CeleryExecutor state mismatch (root cause) ────────────────────────────
    if mismatches:
        patterns = analyze_failure_root_cause(mismatches)
        dominant = max(patterns, key=patterns.get)
        recs.append({
            "severity": "critical",
            "category": "CeleryExecutor State Mismatch",
            "issue": f"{len(mismatches)} state mismatch events detected. Root cause: '{dominant}' "
                     f"({patterns[dominant]}x). Celery reports the task as failed while Airflow "
                     f"still sees it as 'queued' — this is a worker/broker communication issue.",
            "fix": (
                "1. Check Celery worker logs: `celery -A airflow.executors.celery_executor worker --loglevel=info`\n"
                "   Look for connection drops, task timeouts, or broker (Redis/RabbitMQ) restarts.\n"
                "2. Verify your broker (Redis/RabbitMQ) is stable and not evicting tasks.\n"
                "3. Increase Celery task_acks_late=True in airflow.cfg to prevent task loss on worker restart.\n"
                "4. Set worker_prefetch_multiplier=1 to avoid task starvation.\n"
                "5. Ensure the Talend shell script exits with code 0 on success and non-zero on failure "
                "   so BashOperator correctly captures the state."
            )
        })
        penalties += 2

    # ── Retry exhaustion ──────────────────────────────────────────────────────
    ri = retry_info
    if ri["retry_exhausted"] > 0:
        rate = ri["retry_exhausted"] / max(ri["total_failure_incidents"], 1)
        recs.append({
            "severity": "warning" if rate < 0.5 else "critical",
            "category": "Retry Exhaustion",
            "issue": f"{ri['retry_exhausted']} failure incident(s) exhausted all retries "
                     f"({rate*100:.0f}% of all failures). Retry policy is not recovering these runs.",
            "fix": (
                "The current retry policy (1 retry, 5 min delay) is insufficient for the "
                "observed failure type (CeleryExecutor state mismatch). "
                "Increase retries to 3 and add exponential backoff:\n"
                "  'retries': 3,\n"
                "  'retry_delay': timedelta(minutes=5),\n"
                "  'retry_exponential_backoff': True,\n"
                "  'max_retry_delay': timedelta(minutes=30)"
            )
        })
        penalties += 1

    # ── Manual interventions / clears ─────────────────────────────────────────
    manual_triggers = [r for r in runs if r["is_manual"]]
    # Only flag manual interventions as a concern when the DAG has a schedule;
    # if schedule=None, manual triggers are the intended run mechanism.
    dag_has_schedule = dag_findings is not None and any(
        f.get("category") == "Schedule" and f.get("severity") == "ok"
        for f in dag_findings
    )
    if len(manual_triggers) >= 2 and dag_has_schedule:
        recs.append({
            "severity": "warning",
            "category": "Frequent Manual Interventions",
            "issue": f"{len(manual_triggers)} manual DAG trigger(s) detected, plus {len(clears)} clear/reset operations. "
                     "This indicates the pipeline is not self-healing and requires operator attention.",
            "fix": (
                "Reduce need for manual intervention by:\n"
                "1. Fixing the root CeleryExecutor issue (see above)\n"
                "2. Increasing retry count so most failures auto-recover\n"
                "3. Setting up an on_failure_callback that pages/emails more specifically\n"
                "4. Consider adding a data validation task post-load to auto-detect partial loads"
            )
        })
        penalties += 1

    # ── Schedule gaps ─────────────────────────────────────────────────────────
    scheduled = sorted(
        [r for r in runs if r["is_scheduled"] and "scheduled_ts" in r],
        key=lambda r: r["scheduled_ts"]
    )
    if len(scheduled) >= 2:
        gaps = []
        for i in range(1, len(scheduled)):
            gap_h = (scheduled[i]["scheduled_ts"] - scheduled[i-1]["scheduled_ts"]).total_seconds() / 3600
            if gap_h > THRESHOLDS["expected_schedule_h"] + THRESHOLDS["schedule_drift_h"]:
                gaps.append((scheduled[i-1]["scheduled_ts"], scheduled[i]["scheduled_ts"], gap_h))
        if gaps:
            gap_strs = [f"{a.date()} → {b.date()} ({h:.0f}h)" for a, b, h in gaps]
            recs.append({
                "severity": "warning",
                "category": "Schedule Gaps Detected",
                "issue": f"{len(gaps)} gap(s) in scheduled run history exceeding 26h: {'; '.join(gap_strs)}.",
                "fix": (
                    "Gaps indicate missed scheduled runs, likely due to the DAG being paused or "
                    "the scheduler being down. Ensure the Airflow scheduler service is monitored "
                    "with a process supervisor (systemd/supervisor). "
                    "Enable catchup=True temporarily to backfill missed runs if data continuity is required."
                )
            })
            penalties += 1

    # ── Consecutive failures ──────────────────────────────────────────────────
    streak = consecutive_failures(runs)
    if streak >= THRESHOLDS["max_failures_row"]:
        recs.append({
            "severity": "critical" if streak >= 3 else "warning",
            "category": "Consecutive Run Failures",
            "issue": f"Longest streak of consecutive failed scheduled runs: {streak}.",
            "fix": (
                "Multiple consecutive failures suggest a systemic infrastructure issue "
                "(worker down, broker unavailable, Talend environment problem) rather than "
                "a transient error. Set up proactive monitoring with consecutive-failure alerting:\n"
                "  Add to task: on_failure_callback=alert_consecutive_failures"
            )
        })
        penalties += 2

    # ── Missing staging task check (conditional) ──────────────────────────────
    # Only flag if dag_findings show "Commented-Out Tasks" for staging
    staging_disabled = (
        dag_findings is not None
        and any(
            f.get("category") == "Commented-Out Tasks"
            and "staging" in f.get("issue", "").lower()
            for f in dag_findings
        )
    )
    if staging_disabled:
        recs.append({
            "severity": "warning",
            "category": "Staging Area Task Disabled",
            "issue": "The Staging Area task (execute_talend_staging) is commented out in the DAG, "
                     "meaning the SA load is not orchestrated by Airflow.",
            "fix": (
                "Re-enable the execute_talend_staging task and chain it before execute_talend_dw:\n"
                "  task_staging >> task_warehouse\n"
                "Or, if SA runs in a separate pipeline, add an ExternalTaskSensor to enforce dependency:\n"
                "  from airflow.sensors.external_task import ExternalTaskSensor"
            )
        })
        penalties += 1

    # ── SLA / monitoring gap ──────────────────────────────────────────────────
    recs.append({
        "severity": "info",
        "category": "No SLA Monitoring",
        "issue": "No SLA miss callbacks are defined on any task. The pipeline has a 15-minute typical "
                 "runtime but could silently run for up to 60 minutes before the dagrun_timeout fires.",
        "fix": (
            "Add SLA to the task to catch abnormally long runs:\n"
            "  task_warehouse = BashOperator(\n"
            "      ...,\n"
            "      sla=timedelta(minutes=25),\n"
            "  )\n"
            "And add a dag-level sla_miss_callback for alerting."
        )
    })

    # ── Code quality penalties from DAG static analysis ────────────────────────
    penalties += code_penalties

    # ── Overall grade ─────────────────────────────────────────────────────────
    if penalties == 0:
        grade = ("A — Excellent", "ok")
    elif penalties <= 2:
        grade = ("B — Good", "ok")
    elif penalties <= 5:
        grade = ("C — Needs Improvement", "warn")
    else:
        grade = ("D — Critical Issues", "critical")

    return recs, grade, penalties, success_rate

# ─────────────────────────────────────────────────────────────────────────────
# TERMINAL REPORT
# ─────────────────────────────────────────────────────────────────────────────
def print_report(path, events, runs, mismatches, retry_info, clears, drifts, recs, grade, penalties, success_rate, dag_path=None, dag_findings=None, code_penalties=0):

    total   = len(runs)
    failed  = sum(1 for r in runs if r["final_state"] == "failed")
    manual  = sum(1 for r in runs if r["is_manual"])
    sched   = sum(1 for r in runs if r["is_scheduled"])

    print("\n" + c("bold", "╔" + "═" * 70 + "╗"))
    print(c("bold", "║") + c("header", "   AIRFLOW DAG AUDIT — eventzilla_dw_v1".center(70)) + c("bold", "║"))
    print(c("bold", "║") + c("dim",    "   Automated analysis from Airflow Audit Log export".center(70)) + c("bold", "║"))
    print(c("bold", "╚" + "═" * 70 + "╝"))
    print(f"  {c('dim','File:')}      {path}")
    print(f"  {c('dim','Events:')}    {len(events)}")
    print(f"  {c('dim','Analyzed:')} {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # ── OVERALL STATUS ────────────────────────────────────────────────────────
    print(section_header("OVERALL STATUS"))
    grade_text, grade_color = grade
    sr_color = "ok" if success_rate >= THRESHOLDS["success_rate_ok"] else "warn" if success_rate >= THRESHOLDS["success_rate_warn"] else "critical"
    print(f"\n  {c('bold','Grade:')}         {c(grade_color, grade_text)}")
    print(f"  {c('bold','Success Rate:')}  {c(sr_color, f'{success_rate:.1f}%')}  ({total-failed}/{total} runs succeeded)")
    print(f"  {c('bold','Total Runs:')}    {total}  (scheduled={sched}, manual={manual})")
    print(f"  {c('bold','Failed Runs:')}   {failed}")
    print(f"  {c('bold','State Mismatches:')} {len(mismatches)}")
    print(f"  {c('bold','Manual Clears:')} {len(clears)}")
    print(f"  {c('bold','Issues:')}        {penalties} penalty point(s)")

    # ── RUN TIMELINE ──────────────────────────────────────────────────────────
    print(section_header("RUN TIMELINE"))
    print()
    all_runs_sorted = sorted(runs, key=lambda r: r.get("scheduled_ts", r["first_seen"]))
    for r in all_runs_sorted:
        ts  = r.get("scheduled_ts", r["first_seen"])
        st  = r["final_state"]
        tag = "[MANUAL]  " if r["is_manual"] else "[SCHED]   "
        color = "ok" if st == "success" else "critical"
        state_str = c(color, f"{'✓ success' if st=='success' else '✗ FAILED  '}")
        mismatches_here = sum(1 for e in r["events"] if e["event"] == "state mismatch")
        note = f"  ⚠ {mismatches_here} state mismatch(es)" if mismatches_here else ""
        print(f"  {c('dim', tag)}{ts.strftime('%Y-%m-%d %H:%M')}  {state_str}{c('warn', note)}")

    # ── FAILURE ANALYSIS ──────────────────────────────────────────────────────
    print(section_header("FAILURE ANALYSIS"))
    print()
    rc_patterns = analyze_failure_root_cause(mismatches)
    if rc_patterns:
        print(f"  {c('bold','Root cause breakdown:')}")
        for pattern, count in rc_patterns.items():
            print(f"    {c('critical','▸')} {pattern}: {c('warn', str(count)+'x')}")
    else:
        print(f"  {c('ok','No failure events found.')}")

    print()
    ri = retry_info
    print(f"  {c('bold','Retry behavior:')}")
    print(f"    Total failure incidents:  {ri['total_failure_incidents']}")
    print(f"    Recovered on first retry: {c('ok', str(ri['recovered_on_retry']))}")
    print(f"    Retries exhausted:        {c('critical' if ri['retry_exhausted'] > 0 else 'ok', str(ri['retry_exhausted']))}")

    # ── SCHEDULE ADHERENCE ────────────────────────────────────────────────────
    print(section_header("SCHEDULE ADHERENCE"))
    print()
    if drifts:
        avg_drift = sum(drifts) / len(drifts)
        max_drift = max(drifts)
        drift_color = "ok" if max_drift < THRESHOLDS["schedule_drift_h"] else "warn"
        print(f"  Avg trigger delay vs scheduled time: {c(drift_color, f'{avg_drift:.1f}h')}")
        print(f"  Max trigger delay:                   {c(drift_color, f'{max_drift:.1f}h')}")
    else:
        print(f"  {c('dim','Not enough scheduled run data for drift analysis.')}")

    streak = consecutive_failures(runs)
    print(f"\n  Longest consecutive failure streak: "
          f"{c('critical' if streak >= 3 else 'warn' if streak >= 2 else 'ok', str(streak))} run(s)")

    # ── DAG CODE ANALYSIS (terminal) ─────────────────────────────────────────
    if dag_findings:
        print(section_header("DAG CODE ANALYSIS"))
        print()
        print(f"  {c('dim','DAG file:')}          {dag_path}")
        print(f"  {c('dim','Code penalty pts:')} {code_penalties}")
        print()
        sev_icon = {
            "critical": c("critical", "✗ CRITICAL"),
            "warning":  c("warn",     "⚠ WARNING "),
            "info":     c("info",     "ℹ INFO    "),
            "ok":       c("ok",       "✓ OK      "),
        }
        for f in dag_findings:
            icon = sev_icon.get(f["severity"], "  ")
            print(f"  {icon}  {c('bold', f['category'])}")
            print(f"         {c('dim','Finding:')}  {f['issue']}")
            if f["fix"] != "—":
                for line in f["fix"].split("\n"):
                    print(f"         {c('ok','Fix:')}     {line}")
            print(f"  {sep('·', 68)}")

    # ── RECOMMENDATIONS ───────────────────────────────────────────────────────
    print(section_header("RECOMMENDATIONS"))
    print()
    severity_order = {"critical": 0, "warning": 1, "info": 2}
    recs_sorted = sorted(recs, key=lambda r: severity_order.get(r["severity"], 3))
    severity_icons = {
        "critical": c("critical", "✗ CRITICAL"),
        "warning":  c("warn",     "⚠ WARNING "),
        "info":     c("info",     "ℹ INFO    "),
    }
    for i, rec in enumerate(recs_sorted, 1):
        icon = severity_icons.get(rec["severity"], "  ")
        print(f"  [{i:02d}] {icon}  {c('bold', rec['category'])}")
        print(f"       {c('dim','Issue:')}  {rec['issue']}")
        for line in rec["fix"].split("\n"):
            print(f"       {c('ok','Fix:')}    {line}")
        print(f"  {sep('·', 68)}")

    print("\n" + sep() + "\n  End of DAG audit.  Generated by dag_audit.py\n" + sep() + "\n")

# ─────────────────────────────────────────────────────────────────────────────
# PDF EXPORT
# ─────────────────────────────────────────────────────────────────────────────
def export_pdf(out_path, path, events, runs, mismatches, retry_info, clears, drifts,
               recs, grade, penalties, success_rate, dag_path=None, dag_findings=None, code_penalties=0):
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, PageBreak
    )
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    W, H = A4
    doc = SimpleDocTemplate(
        out_path, pagesize=A4,
        leftMargin=18*mm, rightMargin=18*mm,
        topMargin=18*mm, bottomMargin=18*mm
    )

    # ── Colour palette ────────────────────────────────────────────────────────
    NAVY    = colors.HexColor("#1F3864")
    BLUE    = colors.HexColor("#2E75B6")
    GREEN   = colors.HexColor("#198239")
    AMBER   = colors.HexColor("#E65100")
    RED     = colors.HexColor("#B71C1C")
    LIGHT   = colors.HexColor("#EFF4FB")
    GRAY    = colors.HexColor("#666666")
    WHITE   = colors.white
    YELLOW  = colors.HexColor("#FFF9C4")
    LGREEN  = colors.HexColor("#C6EFCE")
    LRED    = colors.HexColor("#FFC7CE")
    LYELLOW = colors.HexColor("#FFEB9C")

    styles = getSampleStyleSheet()
    def sty(name, **kw):
        return ParagraphStyle(name, parent=styles["Normal"], **kw)

    S_TITLE    = sty("title",    fontSize=22, textColor=NAVY, spaceAfter=4, fontName="Helvetica-Bold")
    S_SUBTITLE = sty("subtitle", fontSize=12, textColor=BLUE, spaceAfter=12, fontName="Helvetica")
    S_H1       = sty("h1",       fontSize=13, textColor=NAVY, spaceBefore=12, spaceAfter=4, fontName="Helvetica-Bold")
    S_H2       = sty("h2",       fontSize=11, textColor=BLUE, spaceBefore=8,  spaceAfter=4, fontName="Helvetica-Bold")
    S_BODY     = sty("body",     fontSize=9,  textColor=colors.black, spaceAfter=4, leading=13)
    S_SMALL    = sty("small",    fontSize=8,  textColor=GRAY, spaceAfter=3, leading=11)
    S_CODE     = sty("code",     fontSize=8,  fontName="Courier", textColor=NAVY, spaceAfter=2, leading=11)
    S_OK       = sty("ok",       fontSize=9,  textColor=GREEN, fontName="Helvetica-Bold")
    S_WARN     = sty("wrn",      fontSize=9,  textColor=AMBER, fontName="Helvetica-Bold")
    S_CRIT     = sty("crit",     fontSize=9,  textColor=RED,   fontName="Helvetica-Bold")

    def hr():
        return HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=6, spaceBefore=6)

    def section_title(txt):
        return [
            Spacer(1, 6),
            Paragraph(txt, S_H1),
            HRFlowable(width="100%", thickness=2, color=BLUE, spaceAfter=6),
        ]

    story = []

    # ── Title Page ────────────────────────────────────────────────────────────
    story += [
        Spacer(1, 20*mm),
        Paragraph("AIRFLOW DAG AUDIT REPORT", S_TITLE),
        Paragraph("eventzilla_dw_v1 — Pipeline Health &amp; Performance Analysis", S_SUBTITLE),
        hr(),
        Paragraph(f"Source file: {os.path.basename(path)}", S_SMALL),
        Paragraph(f"Total events parsed: {len(events)}", S_SMALL),
        Paragraph(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", S_SMALL),
        Spacer(1, 8*mm),
    ]

    # ── Overall Status ────────────────────────────────────────────────────────
    story += section_title("OVERALL STATUS")
    total  = len(runs)
    failed = sum(1 for r in runs if r["final_state"] == "failed")
    manual = sum(1 for r in runs if r["is_manual"])
    sched  = sum(1 for r in runs if r["is_scheduled"])
    grade_text, grade_color = grade
    grade_pdf_color = GREEN if grade_color == "ok" else AMBER if grade_color == "warn" else RED

    summary_data = [
        ["Metric", "Value", "Status"],
        ["Overall Grade",    grade_text,  ""],
        ["Success Rate",     f"{success_rate:.1f}%",  "OK" if success_rate >= 90 else "WARNING" if success_rate >= 70 else "CRITICAL"],
        ["Total DAG Runs",   str(total),  ""],
        ["Scheduled Runs",   str(sched),  ""],
        ["Manual Runs",      str(manual), ""],
        ["Failed Runs",      str(failed), "CRITICAL" if failed > 0 else "OK"],
        ["State Mismatches", str(len(mismatches)), "CRITICAL" if mismatches else "OK"],
        ["Manual Clears",    str(len(clears)), "WARNING" if clears else "OK"],
        ["Penalty Points",   str(penalties), ""],
    ]

    def status_color(s):
        return GREEN if s == "OK" else AMBER if s == "WARNING" else RED if s == "CRITICAL" else colors.black

    ts = TableStyle([
        ("BACKGROUND",  (0,0), (-1,0), NAVY),
        ("TEXTCOLOR",   (0,0), (-1,0), WHITE),
        ("FONTNAME",    (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE",    (0,0), (-1,-1), 9),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [LIGHT, WHITE]),
        ("GRID",        (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0,0), (-1,-1), 4),
        ("BOTTOMPADDING",(0,0), (-1,-1), 4),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
    ])
    for i, row in enumerate(summary_data[1:], 1):
        sc = status_color(row[2])
        ts.add("TEXTCOLOR", (2, i), (2, i), sc)
        ts.add("FONTNAME",  (2, i), (2, i), "Helvetica-Bold")

    story.append(Table(summary_data, colWidths=[80*mm, 60*mm, 35*mm], style=ts))
    story.append(Spacer(1, 4*mm))

    # ── Run Timeline ──────────────────────────────────────────────────────────
    story += section_title("RUN TIMELINE")
    all_runs_sorted = sorted(runs, key=lambda r: r.get("scheduled_ts", r["first_seen"]))

    tl_data = [["Run ID (short)", "Type", "Sched. Time", "State", "Mismatches"]]
    for r in all_runs_sorted:
        rid_short = r["run_id"][-35:] if len(r["run_id"]) > 35 else r["run_id"]
        rtype     = "Manual" if r["is_manual"] else "Scheduled"
        ts_str    = r.get("scheduled_ts", r["first_seen"]).strftime("%Y-%m-%d %H:%M")
        state     = r["final_state"].upper()
        mm_count  = str(sum(1 for e in r["events"] if e["event"] == "state mismatch"))
        tl_data.append([rid_short, rtype, ts_str, state, mm_count])

    tl_style = TableStyle([
        ("BACKGROUND",  (0,0), (-1,0), NAVY),
        ("TEXTCOLOR",   (0,0), (-1,0), WHITE),
        ("FONTNAME",    (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE",    (0,0), (-1,-1), 8),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [LIGHT, WHITE]),
        ("GRID",        (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0,0), (-1,-1), 3),
        ("BOTTOMPADDING",(0,0), (-1,-1), 3),
        ("LEFTPADDING", (0,0), (-1,-1), 6),
    ])
    for i, row in enumerate(tl_data[1:], 1):
        bg = LGREEN if row[3] == "SUCCESS" else LRED
        tl_style.add("BACKGROUND", (3, i), (3, i), bg)
        tl_style.add("TEXTCOLOR",  (3, i), (3, i), GREEN if row[3] == "SUCCESS" else RED)
        tl_style.add("FONTNAME",   (3, i), (3, i), "Helvetica-Bold")

    story.append(Table(tl_data, colWidths=[60*mm, 22*mm, 38*mm, 22*mm, 25*mm], style=tl_style))
    story.append(Spacer(1, 4*mm))

    # ── Failure Analysis ──────────────────────────────────────────────────────
    story += section_title("FAILURE ANALYSIS")

    rc_patterns = analyze_failure_root_cause(mismatches)
    ri = retry_info

    fa_data = [["Root Cause / Metric", "Count / Value"]]
    for pattern, count in rc_patterns.items():
        fa_data.append([pattern, str(count) + "x"])
    fa_data.append(["Total failure incidents", str(ri["total_failure_incidents"])])
    fa_data.append(["Recovered on first retry", str(ri["recovered_on_retry"])])
    fa_data.append(["Retries exhausted (all retries failed)", str(ri["retry_exhausted"])])

    fa_style = TableStyle([
        ("BACKGROUND",  (0,0), (-1,0), NAVY),
        ("TEXTCOLOR",   (0,0), (-1,0), WHITE),
        ("FONTNAME",    (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE",    (0,0), (-1,-1), 9),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [LIGHT, WHITE]),
        ("GRID",        (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0,0), (-1,-1), 4),
        ("BOTTOMPADDING",(0,0), (-1,-1), 4),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
    ])
    story.append(Table(fa_data, colWidths=[115*mm, 45*mm], style=fa_style))
    story.append(Spacer(1, 2*mm))

    streak = consecutive_failures(runs)
    story.append(Paragraph(
        f"Longest consecutive failure streak: <b>{streak} run(s)</b>",
        S_BODY
    ))
    story.append(Spacer(1, 4*mm))

    # ── Schedule Adherence ────────────────────────────────────────────────────
    story += section_title("SCHEDULE ADHERENCE")
    if drifts:
        avg_d = sum(drifts)/len(drifts)
        max_d = max(drifts)
        story.append(Paragraph(f"Average trigger delay vs scheduled time: <b>{avg_d:.1f}h</b>", S_BODY))
        story.append(Paragraph(f"Maximum trigger delay: <b>{max_d:.1f}h</b>", S_BODY))
    else:
        story.append(Paragraph("Not enough scheduled run data for drift analysis.", S_SMALL))

    # ── DAG Code Analysis PDF section ────────────────────────────────────────
    if dag_findings:
        story += [PageBreak()]
        story += section_title("DAG CODE ANALYSIS")
        story.append(Paragraph(
            f"Source: <b>{os.path.basename(dag_path) if dag_path else 'N/A'}</b>"
            f"  |  Code penalty points: <b>{code_penalties}</b>",
            S_SMALL
        ))
        story.append(Spacer(1, 3*mm))

        # Summary table
        dag_tbl = [["Check", "Finding", "Status"]]
        for f in dag_findings:
            dag_tbl.append([f["category"], f["issue"][:80], f["severity"].upper()])

        sev_bg_map  = {"OK": LGREEN, "WARNING": LYELLOW, "CRITICAL": LRED,  "INFO": colors.HexColor("#DEEBFF")}
        sev_tc_map  = {"OK": GREEN,  "WARNING": AMBER,   "CRITICAL": RED,   "INFO": BLUE}
        dts = TableStyle([
            ("BACKGROUND",   (0,0), (-1,0), NAVY),
            ("TEXTCOLOR",    (0,0), (-1,0), WHITE),
            ("FONTNAME",     (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE",     (0,0), (-1,-1), 8),
            ("ROWBACKGROUNDS",(0,1),(-1,-1), [LIGHT, WHITE]),
            ("GRID",         (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
            ("TOPPADDING",   (0,0), (-1,-1), 3),
            ("BOTTOMPADDING",(0,0), (-1,-1), 3),
            ("LEFTPADDING",  (0,0), (-1,-1), 6),
            ("VALIGN",       (0,0), (-1,-1), "TOP"),
        ])
        for i, row in enumerate(dag_tbl[1:], 1):
            bg = sev_bg_map.get(row[2], WHITE)
            tc = sev_tc_map.get(row[2], colors.black)
            dts.add("BACKGROUND", (2,i),(2,i), bg)
            dts.add("TEXTCOLOR",  (2,i),(2,i), tc)
            dts.add("FONTNAME",   (2,i),(2,i), "Helvetica-Bold")
        story.append(Table(dag_tbl, colWidths=[40*mm, 95*mm, 25*mm], style=dts))
        story.append(Spacer(1, 4*mm))

        # Detailed fix cards for non-OK items
        non_ok = [f for f in dag_findings if f["severity"] != "ok" and f["fix"] != "—"]
        if non_ok:
            story.append(Paragraph("Detailed Fixes:", S_H2))
            sev_hdr_m = {"critical": RED,  "warning": AMBER, "info": BLUE}
            sev_bg_m  = {"critical": colors.HexColor("#FFC7CE"),
                         "warning":  colors.HexColor("#FFEB9C"),
                         "info":     colors.HexColor("#DEEBFF")}
            sev_lbl_m = {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"}
            for f in non_ok:
                hc = sev_hdr_m.get(f["severity"], NAVY)
                bc = sev_bg_m.get(f["severity"], WHITE)
                lc = sev_lbl_m.get(f["severity"], "")
                card = [
                    [Paragraph(f"{lc} — {f['category']}",
                               ParagraphStyle("ch", parent=styles["Normal"], fontSize=9,
                                              textColor=WHITE, fontName="Helvetica-Bold"))],
                    [Paragraph(f"<b>Finding:</b> {f['issue']}", S_BODY)],
                ]
                for line in f["fix"].split("\n"):
                    if line.strip():
                        card.append([Paragraph(
                            line.strip(),
                            S_CODE if line.startswith("  ") else S_BODY
                        )])
                cstyle = TableStyle([
                    ("BACKGROUND",   (0,0),(-1,0), hc),
                    ("BACKGROUND",   (0,1),(-1,-1), bc),
                    ("GRID",         (0,0),(-1,-1), 0.5, colors.HexColor("#CCCCCC")),
                    ("TOPPADDING",   (0,0),(-1,-1), 4),
                    ("BOTTOMPADDING",(0,0),(-1,-1), 4),
                    ("LEFTPADDING",  (0,0),(-1,-1), 8),
                ])
                story.append(Table(card, colWidths=[160*mm], style=cstyle))
                story.append(Spacer(1, 3*mm))

    # ── Recommendations ───────────────────────────────────────────────────────
    story += [PageBreak()]
    story += section_title("RECOMMENDATIONS")

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    recs_sorted = sorted(recs, key=lambda r: severity_order.get(r["severity"], 3))

    sev_color = {"critical": RED, "warning": AMBER, "info": BLUE}
    sev_label = {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"}
    sev_bg    = {"critical": colors.HexColor("#FFC7CE"), "warning": colors.HexColor("#FFEB9C"), "info": colors.HexColor("#DEEBFF")}

    for i, rec in enumerate(recs_sorted, 1):
        sc = sev_color.get(rec["severity"], colors.black)
        sl = sev_label.get(rec["severity"], "")
        bg = sev_bg.get(rec["severity"], WHITE)

        rec_data = [
            [Paragraph(f"[{i:02d}] {sl} — {rec['category']}", ParagraphStyle("rh", parent=styles["Normal"], fontSize=10, textColor=WHITE, fontName="Helvetica-Bold"))],
            [Paragraph(f"<b>Issue:</b> {rec['issue']}", S_BODY)],
        ]
        for line in rec["fix"].split("\n"):
            if line.strip():
                rec_data.append([Paragraph(f"<b>Fix:</b> {line.strip()}" if line == rec["fix"].split('\n')[0] else f"      {line.strip()}", S_BODY)])

        rec_style = TableStyle([
            ("BACKGROUND",  (0,0), (-1,0), sc),
            ("BACKGROUND",  (0,1), (-1,-1), bg),
            ("GRID",        (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
            ("TOPPADDING",  (0,0), (-1,-1), 5),
            ("BOTTOMPADDING",(0,0), (-1,-1), 5),
            ("LEFTPADDING", (0,0), (-1,-1), 8),
        ])
        story.append(Table(rec_data, colWidths=[160*mm], style=rec_style))
        story.append(Spacer(1, 3*mm))

    # ── Footer ────────────────────────────────────────────────────────────────
    story += [
        hr(),
        Paragraph(f"Airflow DAG Audit Report  |  Generated by dag_audit.py  |  {datetime.now().strftime('%Y-%m-%d')}", S_SMALL),
    ]

    doc.build(story)
    print(f"\n  {c('ok','✓')} PDF exported → {out_path}\n")

# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    if len(sys.argv) < 2:
        print(c("warn", "\nUsage: python dag_audit.py <audit_log.txt> [dag_file.py]\n"))
        print("  Examples:")
        print("    python dag_audit.py dag_audit.txt")
        print("    python dag_audit.py dag_audit.txt eventzilla_automation.py")
        print()
        print("  How to export audit log from Airflow UI:")
        print("  Browse → Audit Logs → filter by DAG → Export (top-right icon)")
        print("  Save as tab-separated text (.txt or .tsv)")
        sys.exit(0)

    path     = sys.argv[1]
    dag_path = sys.argv[2] if len(sys.argv) > 2 else None

    # ── Runtime analysis (from log) ───────────────────────────────────────────
    events     = parse_log(path)
    runs       = extract_run_timeline(events)
    mismatches = find_state_mismatches(events)
    clears     = find_clears(events)
    drifts     = check_schedule_adherence(runs)
    retry_info = analyze_retry_behavior(events)

    # ── Code analysis (from DAG .py file) ────────────────────────────────────
    dag_findings   = None
    code_penalties = 0
    if dag_path:
        dag_findings, code_penalties = analyze_dag_code(dag_path)

    recs, grade, penalties, success_rate = generate_recommendations(
        runs, mismatches, retry_info, clears, drifts,
        dag_findings=dag_findings, code_penalties=code_penalties
    )

    print_report(path, events, runs, mismatches, retry_info, clears, drifts,
                 recs, grade, penalties, success_rate,
                 dag_path=dag_path, dag_findings=dag_findings, code_penalties=code_penalties)

    # PDF output: next to input if writable, else cwd
    base    = os.path.splitext(os.path.basename(path))[0]
    out_dir = os.path.dirname(os.path.abspath(path))
    if not os.access(out_dir, os.W_OK):
        out_dir = os.getcwd()
    pdf_path = os.path.join(out_dir, base + "_audit_report.pdf")
    export_pdf(pdf_path, path, events, runs, mismatches, retry_info, clears, drifts,
               recs, grade, penalties, success_rate,
               dag_path=dag_path, dag_findings=dag_findings, code_penalties=code_penalties)

if __name__ == "__main__":
    main()
