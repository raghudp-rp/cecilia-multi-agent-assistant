# Cecilia - Multi-Agent AI Assistant

Cecilia is a multi-agent AI assistant designed around a central manager
that coordinates specialist agents to handle different business functions.

The project is being developed in Python, with PostgreSQL-based
observability, model usage tracking, and cost monitoring.

## Current Project Status

**Milestone:** Initial project foundation  
**Version:** 0.1  
**Status:** Active development

### Implemented

- Cecilia manager and agent orchestration foundation.
- Sally: Sales specialist with Google Sheets integration.
- Lakshmi: Finance specialist with financial data analysis.
- Anthropic and OpenAI model client integrations.
- PostgreSQL database connectivity.
- Execution traces, spans, and interaction event logging.
- Model usage and token-cost tracking.
- Model pricing repository.
- FastAPI application interface.
- Initial automated and functional test scripts.

### In Progress

- Carol: CRM and customer support specialist.
- Company policy RAG foundation using parent-child chunking.
- PostgreSQL pgvector integration.
- Independent testing of Carol and policy retrieval.
- Integration of Carol and Lakshmi into Cecilia orchestration.

### Planned

- Complete specialist-agent integration.
- End-to-end multi-agent testing.
- Improved observability and operational monitoring.
- Deployment and CI/CD pipeline.

## Architecture Overview

Cecilia follows a manager-specialist architecture.

The central Cecilia manager interprets user requests and delegates
appropriate tasks to specialist agents.

Current and planned specialists:

| Agent | Responsibility | Status |
|---|---|---|
| Cecilia | Manager and orchestration | Foundation implemented |
| Sally | Sales management and analysis | Implemented |
| Lakshmi | Finance and financial analysis | Implemented |
| Carol | CRM, customer support and policy queries | In progress |

## Technology Stack

- Python
- OpenAI API
- Anthropic API
- Google Sheets API
- FastAPI
- PostgreSQL
- Psycopg
- SQL-based observability and billing components
- pgvector (installation in progress)

## Project Structure

```text
cecilia-multi-agent-assistant/
|
|-- app/
|   |-- billing/
|   |   |-- db.py
|   |   |-- event_logger.py
|   |   |-- pricing_repository.py
|   |
|   |-- anthropic_client.py
|   |-- cecilia.py
|   |-- google_sheets.py
|   |-- lakshmi.py
|   |-- main.py
|   |-- openai_client.py
|   |-- sally.py
|
|-- database/
|   |-- schema.sql
|
|-- test_billing_db.py
|-- test_cecilia_orchestration.py
|-- test_cecilia_sally_trace.py
|-- test_claude.py
|-- test_event_logger.py
|-- test_google_sheets.py
|-- test_postgres.py
|-- test_pricing_repository.py
|-- test_pricing_repository_functional.py
|-- test_read_sales.py
|
|-- .gitignore
|-- README.md
```

## Local Development

### Prerequisites

- Python
- PostgreSQL
- Git
- API access for the configured AI model providers
- Google service account credentials for Google Sheets integration

### Setup

Clone the repository:

```bash
git clone https://github.com/raghudp-rp/cecilia-multi-agent-assistant.git
cd cecilia-multi-agent-assistant
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the project dependencies:

```powershell
python -m pip install -r requirements.txt

Configure the required environment variables in a local `.env` file.
Never commit API keys, passwords, or service-account credentials.

Database configuration and schema are maintained under `database/`.

## Security

- API keys and environment-specific configuration must remain outside Git.
- Google service-account credentials must never be committed.
- The `.gitignore` file excludes local secrets, virtual environments,
  generated Python files, and local database files.
- Do not place personally identifiable customer information in
  demonstration or test data unless explicitly required and protected.

## Development Approach

The project is being developed incrementally.

Each specialist is built and tested independently before integration
into the central Cecilia manager.

Features are documented according to their actual implementation
status. Planned capabilities should not be treated as completed
functionality.

## Repository

https://github.com/raghudp-rp/cecilia-multi-agent-assistant

## License

No open-source license has been assigned yet.
