from airflow import DAG
from airflow.operators.bash import BashOperator
from datetime import datetime, timedelta
from airflow.utils.email import send_email



def success_email(context):
    dag_run = context.get('dag_run')
    subject = f"Eventzilla Success: {dag_run.dag_id}"
    body = f"The Data Warehouse pipeline finished successfully at {datetime.now()}"
    send_email(to='barabenkhedher@gmail.com', subject=subject, html_content=body)


default_args = {
    'owner': 'Bara',
    'retries': 1,
    'retry_delay': timedelta(minutes=5),
    'email': ['barabenkhedher@gmail.com'],
    'email_on_failure': True,
    'email_on_success': True,
}

with DAG(
    dag_id='eventzilla_dw_v1',
    default_args=default_args,
    start_date=datetime(2026, 3, 23),
    schedule='0 19 * * *',
    catchup=False,
    dagrun_timeout=timedelta(minutes=60),
    tags=['eventzilla', 'talend', 'bi_pipeline']
) as dag:

    # Task 1: Staging Area (COMMITED OUT - Not appearing in UI)
    # task_staging = BashOperator(
    #     task_id='execute_talend_staging',
    #     bash_command='sh /opt/airflow/talend_jobs/MasterJob_SA/MasterJob_SA_run.sh '
    # )

    # Task 2: Data Warehouse
    task_warehouse = BashOperator(
        task_id='execute_talend_dw',
        bash_command='sh /opt/airflow/talend_jobs/MasterJob_DW/MasterJob_DW_run.sh ',
        on_success_callback=success_email
    )

    # Orchestration: Now only triggers the Warehouse task
    task_warehouse