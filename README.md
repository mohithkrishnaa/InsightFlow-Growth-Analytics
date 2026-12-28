

<img src="assets/logo.png" alt="InsightFlow Logo" width="140"/>

# InsightFlow

### Enterprise Customer Journey & Growth Analytics Platform

Transform customer interactions into actionable business intelligence through executive dashboards, funnel analytics, marketing attribution, customer intelligence, and experimentation insights.

![Python](https://img.shields.io/badge/Python-3.12-blue?style=for-the-badge&logo=python)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-red?style=for-the-badge&logo=streamlit)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-336791?style=for-the-badge&logo=postgresql)
![Plotly](https://img.shields.io/badge/Plotly-Interactive%20Charts-3F4F75?style=for-the-badge&logo=plotly)
![SQL](https://img.shields.io/badge/SQL-Analytics-green?style=for-the-badge)
![Pytest](https://img.shields.io/badge/Tested-118%20Tests-success?style=for-the-badge)

---

# Overview

InsightFlow is an enterprise-inspired customer journey and growth analytics platform designed to help organizations understand how users move through the acquisition funnel—from first interaction to successful conversion.

Using SQL analytics, PostgreSQL, Python, and interactive dashboards, the platform transforms customer events into meaningful business intelligence for marketing, product, and executive teams.

The project simulates a real-world fintech analytics ecosystem using a fictional company, **PaisaOne**, enabling end-to-end analysis of customer acquisition, marketing performance, conversion funnels, and experimentation.

---

# Dashboard Preview


## Executive Overview
<img width="1280" height="782" alt="Executive Overview" src="https://github.com/user-attachments/assets/194587f3-725d-4d75-bcc6-d47e58ad5e00" />


Provides a consolidated view of business KPIs, customer growth, conversion metrics, and operational performance.


---

## Funnel Analytics
<img width="1280" height="782" alt="Funnel Analytics" src="https://github.com/user-attachments/assets/8cdb564d-de4f-4589-9535-7720b3289ad9" />



Visualizes customer movement across acquisition stages while identifying conversion bottlenecks and drop-off points.



---

## Marketing Attribution

<img width="1280" height="782" alt="Marketing Attribution" src="https://github.com/user-attachments/assets/3e4977aa-d457-4568-bd46-2b84c701f532" />



Measures campaign effectiveness across acquisition channels using attribution metrics and channel-level performance indicators.


---

## Customer Intelligence

<img width="1280" height="780" alt="Customer Portfolio Analytics" src="https://github.com/user-attachments/assets/bb8e4253-7587-4179-92f6-259412691982" />


Analyzes customer demographics, behavioural patterns, geographic distribution, and engagement trends.


---

## Experiment Analytics

<img width="1280" height="782" alt="Experiment Analytics" src="https://github.com/user-attachments/assets/8ad9e9bb-4e24-48d8-97fa-d826be421cfd" />


Tracks A/B experiments, compares performance metrics, and evaluates experiment outcomes.


---

# Key Features

- Executive KPI dashboard
- Customer acquisition funnel analysis
- Marketing attribution analytics
- Customer intelligence dashboards
- Geographic performance analysis
- Interactive Plotly visualizations
- SQL-powered analytics layer
- PostgreSQL data warehouse
- Enterprise-inspired UI
- Dark theme interface
- Modular architecture
- Reusable analytics components
- Responsive layouts
- Cached analytics queries
- Automated testing

---

# Business Scenario

InsightFlow models the analytics infrastructure for **PaisaOne**, a fictional digital lending platform.

Business teams require visibility into:

- Customer acquisition performance
- Funnel conversion rates
- Marketing channel effectiveness
- Geographic trends
- Loan application behaviour
- Experiment performance
- Executive KPIs

Instead of relying on disconnected reports, InsightFlow consolidates these insights into a unified analytics platform.

---

# Architecture

```
                    Synthetic Data
                          │
                          ▼
                PostgreSQL Data Warehouse
                          │
                          ▼
                 SQL Analytics Layer
                          │
                          ▼
                Analytics Service Layer
                          │
                          ▼
             Interactive Streamlit Dashboard
                          │
                          ▼
          Executive Business Intelligence
```

---

# Technology Stack

| Category | Technologies |
|----------|--------------|
| Programming | Python |
| Dashboard | Streamlit |
| Database | PostgreSQL |
| Query Layer | SQL |
| Visualization | Plotly |
| Data Processing | Pandas, NumPy |
| Testing | Pytest |
| Styling | HTML, CSS |
| Version Control | Git, GitHub |

---

# Project Structure

```
InsightFlow/

├── .streamlit/
│   └── config.toml
├── assets/
│   ├── logo.png
│   ├── india_map.png
│   └── styles.css
├── docs/
│   ├── FINAL_QA_REPORT.md
│   ├── NEON_DATABASE_SETUP.md
│   ├── PERFORMANCE_OPTIMIZATION.md
│   └── STREAMLIT_DEPLOYMENT_READINESS.md
├── scripts/
│   └── seed_neon.py
├── sql/
│   ├── schema.sql
│   ├── indexes.sql
│   ├── indexes_recommended.sql
│   ├── attribution_queries.sql
│   ├── customer_queries.sql
│   ├── experiment_queries.sql
│   └── funnel_queries.sql
├── src/
│   ├── components/
│   ├── database/
│   ├── data_generation/
│   ├── pages/
│   ├── queries/
│   ├── services/
│   └── utils/
├── tests/
├── .python-version
├── app.py
├── config.py
├── requirements.txt
├── requirements-dev.txt
└── README.md
```


---

# Installation

Clone the repository

```bash
git clone https://github.com/mohithkrishnaa/InsightFlow-Growth-Analytics.git
```

Move into the project

```bash
cd InsightFlow-Growth-Analytics
```

Install dependencies

- **`requirements.txt`** installs minimal **runtime** dependencies needed to run the Streamlit dashboard.
- **`requirements-dev.txt`** includes `requirements.txt` plus **development, testing, and data-generation** dependencies (`pytest`, `pydantic`, `PyYAML`, `Faker`).

```bash
# Runtime only (Streamlit app)
pip install -r requirements.txt

# Or full development & testing environment
pip install -r requirements-dev.txt
```

Create your environment file

```text
cp .env.example .env
```

Configure local PostgreSQL credentials inside `.env` (or configure `DATABASE_URL` for Neon PostgreSQL).

Launch the application

```bash
streamlit run app.py
```

### Deployment & Engineering Documentation

- [Neon Database Setup Guide](docs/NEON_DATABASE_SETUP.md)
- [Streamlit Deployment Readiness Guide](docs/STREAMLIT_DEPLOYMENT_READINESS.md)
- [Performance Optimization Report](docs/PERFORMANCE_OPTIMIZATION.md)
- [Final Pre-Deployment QA Report](docs/FINAL_QA_REPORT.md)

---

# Testing

Run all tests (requires `requirements-dev.txt`):

```bash
pytest
```

The project includes 118 automated tests covering analytics logic, database configuration, Neon seeding checks, synthetic data generation, and Streamlit dashboard rendering.

---

# Highlights

- Enterprise-inspired dashboard experience
- PostgreSQL-backed analytics
- Interactive business intelligence visualizations
- Modular software architecture
- SQL-driven analytics layer
- Automated testing
- Responsive interface
- Scalable code organization

---

# Future Roadmap

- Predictive analytics
- Machine learning integration
- Real-time event streaming
- User authentication
- Role-based access control
- Live cloud deployment (deployment preparation complete; Neon provisioning pending)
- REST API
- Scheduled reporting
- Export to PDF and Excel

---

# About the Author

## Mohith Krishna

B.Tech Computer Science (AI & Data Engineering)

Passionate about Data Analytics, Product Analytics, Business Intelligence, and AI-powered decision systems.

- GitHub: https://github.com/mohithkrishnaa
- LinkedIn: https://www.linkedin.com/in/mohith-krishnaa/

---

# License

This project is licensed under the MIT License.

---

<div align="center">

### If you found this project useful, consider giving it a ⭐

**InsightFlow — Turning customer data into actionable business intelligence.**

</div>
