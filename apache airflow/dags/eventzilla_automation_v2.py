import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from airflow.sdk import DAG
from airflow.operators.bash import BashOperator
from datetime import datetime, timedelta

# ---------------------------------------------------------------------------
# SMTP config — read directly from environment (same vars as docker-compose)
# ---------------------------------------------------------------------------
SMTP_HOST     = os.environ.get("AIRFLOW__SMTP__SMTP_HOST", "smtp.gmail.com")
SMTP_PORT     = int(os.environ.get("AIRFLOW__SMTP__SMTP_PORT", 587))
SMTP_USER     = os.environ.get("AIRFLOW__SMTP__SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("AIRFLOW__SMTP__SMTP_PASSWORD", "")
ALERT_EMAIL   = os.environ.get("AIRFLOW__SMTP__SMTP_MAIL_FROM", SMTP_USER)


# ---------------------------------------------------------------------------
# Core send function — uses smtplib directly, bypasses Airflow email layer
# ---------------------------------------------------------------------------

def _send_email(subject: str, html_body: str):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = SMTP_USER
    msg["To"]      = ALERT_EMAIL
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, ALERT_EMAIL, msg.as_string())


# ---------------------------------------------------------------------------
# Email callbacks
# ---------------------------------------------------------------------------

def success_email(context):
    dag_run        = context["dag_run"]
    task_instance  = context["task_instance"]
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
    _send_email(subject, body)


def failure_email(context):
    dag_run        = context["dag_run"]
    task_instance  = context["task_instance"]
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
    _send_email(subject, body)


# ---------------------------------------------------------------------------
# Default args
# ---------------------------------------------------------------------------

default_args = {
    "owner": "Bara",
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
    "email_on_failure": False,
    "email_on_retry": False,
}

# ---------------------------------------------------------------------------
# DAG
# ---------------------------------------------------------------------------

with DAG(
    dag_id="eventzilla_pipline_v1",
    default_args=default_args,
    description="Eventzilla staging → DW pipeline via Talend",
    schedule=None,
    start_date=datetime(2026, 3, 23),
    catchup=False,
    dagrun_timeout=timedelta(minutes=30),
    max_active_runs=1,
    tags=["eventzilla", "talend", "bi_pipeline"],
) as dag:

    task_staging = BashOperator(
        task_id="execute_talend_staging",
        bash_command="sh /opt/airflow/talend_jobs/MasterJob_SA/MasterJob_SA_run.sh ",
        on_success_callback=success_email,
        on_failure_callback=failure_email,
        execution_timeout=timedelta(minutes=20),
    )

    task_warehouse = BashOperator(
        task_id="execute_talend_dw",
        bash_command="sh /opt/airflow/talend_jobs/MasterJob_DW/MasterJob_DW_run.sh ",
        on_success_callback=success_email,
        on_failure_callback=failure_email,
        execution_timeout=timedelta(minutes=20),
    )

    task_staging >> task_warehouse
