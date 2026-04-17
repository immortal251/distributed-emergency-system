# Distributed Emergency Dispatch System

## Overview
This project is a distributed microservices-based emergency response system designed to coordinate ambulances, hospitals, and incidents efficiently.

## Architecture
The system consists of multiple services:

- **API Gateway** – Entry point for all requests
- **Coordinator Service** – Handles decision-making and service coordination
- **Ambulance Service** – Manages ambulance availability and dispatch
- **Hospital Service** – Tracks hospital capacity
- **Incident Service** – Handles emergency incidents
- **GUI Dashboard** – Visual interface for monitoring

## Features
- Distributed system design
- Microservices architecture
- Coordinator-based decision logic
- Real-time emergency handling

## How to Run

```bash
python launch.py
.
├── api_gateway.py
├── gui_dashboard.py
├── launch.py
├── services/
│   ├── ambulance_service.py
│   ├── coordinator_service.py
│   ├── hospital_service.py
│   ├── incident_service.py
