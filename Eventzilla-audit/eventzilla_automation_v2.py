from airflow.sdk import DAG
from airflow.operators.bash import BashOperator
from airflow.utils.email import send_email
from datetime import datetime, timedelta


# ---------------------------------------------------------------------------
# Email callbacks
# ---------------------------------------------------------------------------

def success_email(context):
    dag_run = context["dag_run"]
    task_instance = context["task_instance"]
    subject = f"✅ Eventzilla Success: {dag_run.dag_id} — {task_instance.task_id}"
    body = f"""
    <h3>Pipeline Task Succeeded</h3>
    <ul>
        <li><b>DAG:</b> {dag_run.dag_id}</li>
        <li><b>Task:</b> {task_instance.task_id}</li>
        <li><b>Execution Date:</b> {context['logical_date']}</li>
        <li><b>Finished At:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</li>
    </ul>
    """
    send_email(to="barabenkhedher@gmail.com", subject=subject, html_content=body)


def failure_email(context):
    dag_run = context["dag_run"]
    task_instance = context["task_instance"]
    subject = f"❌ Eventzilla FAILED: {dag_run.dag_id} — {task_instance.task_id}"
    body = f"""
    <h3>Pipeline Task Failed</h3>
    <ul>
        <li><b>DAG:</b> {dag_run.dag_id}</li>
        <li><b>Task:</b> {task_instance.task_id}</li>
        <li><b>Execution Date:</b> {context['logical_date']}</li>
        <li><b>Log URL:</b> <a href="{task_instance.log_url}">{task_instance.log_url}</a></li>
    </ul>
    """
    send_email(to="barabenkhedher@gmail.com", subject=subject, html_content=body)


# ---------------------------------------------------------------------------
# Default args — only keys Airflow actually recognises here
# ---------------------------------------------------------------------------

default_args = {
    "owner": "Bara",
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
    # email_on_failure/success at task level is driven by the callbacks below,
    # not by these keys (email_on_success is not a valid default_args key).
    "email_on_failure": False,  # disabled — handled by failure_email callback
    "email_on_retry": False,
}

# ---------------------------------------------------------------------------
# DAG
# ---------------------------------------------------------------------------

with DAG(
    dag_id="eventzilla_pipline_v1",
    default_args=default_args,
    description="Eventzilla staging → DW pipeline via Talend",
    # Set to None when you want manual-only runs (no auto-trigger on startup).
    # Restore '0 19 * * *' when you're ready for scheduled runs.
    schedule=None,
    start_date=datetime(2026, 3, 23),
    catchup=False,                        # never back-fill missed runs
    dagrun_timeout=timedelta(minutes=30),
    max_active_runs=1,                    # prevent overlapping runs
    tags=["eventzilla", "talend", "bi_pipeline"],
) as dag:

    # ------------------------------------------------------------------
    # Task 1 — Staging Area
    # ------------------------------------------------------------------
    task_staging = BashOperator(
        task_id="execute_talend_staging",
        bash_command=(
            "sh /opt/airflow/talend_jobs/MasterJob_SA/MasterJob_SA_run.sh "
        ),
        on_success_callback=success_email,
        on_failure_callback=failure_email,
    )

    # ------------------------------------------------------------------
    # Task 2 — Data Warehouse
    # ------------------------------------------------------------------
    task_warehouse = BashOperator(
        task_id="execute_talend_dw",
        bash_command=(
            "sh /opt/airflow/talend_jobs/MasterJob_DW/MasterJob_DW_run.sh "
        ),
        on_success_callback=success_email,
        on_failure_callback=failure_email,
    )

    # ------------------------------------------------------------------
    # Orchestration
    # ------------------------------------------------------------------
    task_staging >> task_warehouse
