Eventzilla: End-to-End Business Intelligence Ecosystem
📋 Project Overview
Eventzilla is a comprehensive data analytics platform designed for the Tunisian events marketplace. The project focuses on transforming raw operational data into actionable executive insights, featuring automated data pipelines, row-level security, and proactive alerting systems.

🏗️ Architecture & Tech Stack
Database: PostgreSQL (Hosted in Docker).

ETL/Orchestration: [Mention if you used Talend/Airflow/SSIS] for data movement.

Analytics Engine: Power BI Desktop & Power BI Service.

Connectivity: On-premises Data Gateway (Configured for local Docker-to-Cloud bridging).

Automation: Power Automate for KPI threshold alerting.

🚀 Key Features
1. Automated Data Pipeline
Local-to-Cloud Bridge: Configured via a Power BI Gateway using a static local IP (192.168.100.4) to ensure seamless communication with the Dockerized PostgreSQL instance.

Scheduled Refresh: Data is automatically synchronized daily at [Insert Time], ensuring the Executive Synthesis is always current.

2. Executive Synthesis Dashboard
AI-Driven Insights: Integration of Smart Narrative visuals to provide automated textual summaries of performance trends.

KPI Tracking: High-level monitoring of Revenue, Cancellation Rates, and Provider Performance across Tunisian governorates.

Geospatial Analysis: Mapping of event distribution and revenue density.

3. Advanced Security (RLS)
Row-Level Security: Implemented dynamic filtering using USERPRINCIPALNAME().

Privacy: Ensures that service providers can only access data relevant to their own bookings while administrators maintain a global view.

4. Proactive Alerting (Power Automate)
Threshold Monitoring: Automated flows triggered when critical KPIs (e.g., Cancellation Rate > 20%) breach defined limits.

Multi-Channel Notifications: Instant alerts sent via Microsoft Teams and Email to stakeholders.

5. Mobile Optimization
Responsive Design: Dedicated mobile layout optimized for on-the-go monitoring, featuring touch-friendly slicers and vertical KPI stacking.

🛠️ Setup & Installation
Database: Ensure the Docker container is running with port 5432 exposed.

Gateway: Install the Power BI On-premises Gateway and sign in with your organizational account.

Connection: Update the Data Source Settings in Power BI to point to your local machine's IPv4 address.

Publish: Upload the .pbix file to your Power BI Workspace and configure credentials in the Service settings.

