# CargoFlow

CargoFlow is a comprehensive system designed to manage and process shipment and vessel data submissions. This system integrates **frontend data submission**, **email ingestion**, **background processing**, **data validation**, and **report generation** for the shipping and logistics industry. The core components of this system include FastAPI, Celery, RabbitMQ, PostgreSQL, Redis, and automated PDF/DOCX document generation.

## Features

- **Frontend and Email Ingestion Channels**: Accepts data from both a web-based frontend and via email submission.
- **Data Validation**: Ensures data integrity and correctness by validating the incoming shipment and vessel details.
- **Background Processing**: Handles asynchronous task processing using Celery and RabbitMQ, including deep validation and report generation.
- **Report Generation**: Generates **PDF** and **DOCX** reports with structured shipment and vessel data.
- **Database Storage**: Stores data in PostgreSQL, with caching for performance via Redis.
- **Audit Logging**: Tracks all user actions, system events, and processing steps for traceability and compliance.
- **Monitoring & Alerts**: Real-time monitoring of system health and performance using Prometheus and Grafana.
- **Email Notifications**: Sends confirmation emails, notifications for missing documents, and delivery of final reports.

## System Architecture

CargoFlow follows a **microservices-oriented** architecture, integrating the following components:

- **Frontend**: Provides a UI for users to submit shipment and vessel details.
- **Email Ingestion Service**: Parses emails with structured data or attachments and submits them to the processing pipeline.
- **FastAPI**: API service responsible for validating incoming data, handling requests, and generating events for RabbitMQ.
- **RabbitMQ**: Message queue system used to pass validated data to background workers for processing.
- **Celery**: Asynchronous task queue for background processing, including validation, data lookup, and report generation.
- **PostgreSQL**: Database for persisting validated shipment and vessel data.
- **Redis**: Caching layer to reduce database load for frequently accessed data.
- **Prometheus & Grafana**: Monitoring tools for tracking system performance and generating alerts.
- **Audit Logs**: Centralized logging to track user and system actions, ensuring traceability and compliance.

## Installation & Setup

To get started with CargoFlow, follow these steps:

### 1. Clone the repository:
```bash
git clone https://github.com/your-username/cargo-flow.git
cd cargo-flow
````

### 2. Set up environment variables:

Create a `.env` file in the root directory and add your environment-specific variables (e.g., database URLs, email settings, etc.)

### 3. Install dependencies:

```bash
pip install -r requirements.txt
```

### 4. Set up services:

* **PostgreSQL**: Set up a PostgreSQL database and configure the connection in the `.env` file.
* **RabbitMQ**: Install and run RabbitMQ (or use a hosted solution).
* **Redis**: Set up Redis for caching.
* **Celery**: Install Celery and configure it to run in the background.

### 5. Start the system:

Run the necessary services (FastAPI, Celery workers, RabbitMQ, Redis) using Docker Compose or manually.

```bash
uvicorn main:app --reload  # FastAPI development server
celery -A tasks worker --loglevel=info  # Celery worker
```

### 6. Run tests:

```bash
pytest
```

## Usage

Once the system is running, you can:
* **Submit data** via the web interface (frontend).
* **Submit data via email** to the dedicated address (e.g., [shipments@yourdomain.com](mailto:shipments@yourdomain.com)).
* **Monitor task progress** via Celery logs or the status API.
* **View generated reports** (PDF/DOCX) from the system or via email.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Contributions

Contributions are welcome! Please fork the repository and submit a pull request with your changes. Make sure to follow the **code style guidelines** and write appropriate tests for new features.
