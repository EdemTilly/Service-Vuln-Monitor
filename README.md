# Vulnerability Monitor

Scheduled vulnerability monitoring pipeline for a solo SOC analyst.

## Overview

A scheduled scraper that monitors public security sources and CVE feeds for vulnerabilities matching an internal asset/version database, then delivers structured alerts via SMTP email.

## Baseline Milestone (v0.1.0)

This is the foundational commit establishing the project scaffold:

- **Python Project Structure**: Standard `src/`, `tests/`, configuration layout
- **Configuration Loader**: Environment-based config with comprehensive validation (`src/config.py`)
- **Environment Example**: `.env.example` with all required variables and documentation
- **Build Configuration**: `pyproject.toml` with Python 3.12+, dependencies, and pytest setup
- **Test Foundation**: Unit and integration test directories with basic config validation tests

## Future Components

- **Migration Runner**: Database schema initialization and versioning
- **Scraper**: Fetch vulnerability data from NVD, Exploit-DB, Full Disclosure
- **Alert Worker**: Match vulnerabilities against assets and deliver SMTP alerts
- **PostgreSQL**: Durable state store and alert queue

## Getting Started

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd Service-Vuln-Monitor-
   ```

2. Set up a Python 3.12 environment and install dependencies:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -e ".[dev]"
   ```

3. Configure your environment:
   ```bash
   cp .env.example .env
   # Edit .env with your actual values
   ```

4. Run tests:
   ```bash
   pytest
   ```

## Project Structure

```
src/
  __init__.py
  config.py              # Configuration loader and validation
  db/
    __init__.py
    migrations/          # Database migration scripts
  sources/
    __init__.py          # Vulnerability source clients (NVD, Exploit-DB, etc.)
  matching/
    __init__.py          # Vulnerability-to-asset matching logic

tests/
  __init__.py
  conftest.py            # Pytest configuration
  unit/                  # Unit tests
  integration/           # Integration tests
```
