#!/usr/bin/env python3
"""
Master Launcher - Starts all microservices for the Emergency Dispatch System
"""
import subprocess
import sys
import time
import signal
import os

processes = []

def start_service(script, args=None, name="service"):
    cmd = [sys.executable, script] + (args or [])
    env = os.environ.copy()
    p = subprocess.Popen(cmd, cwd=os.path.dirname(os.path.abspath(script)), env=env)
    processes.append((name, p))
    print(f"  ✓ Started {name} (PID {p.pid})")
    return p

def shutdown(sig, frame):
    print("\n\n🛑 Shutting down all services...")
    for name, p in processes:
        print(f"  Stopping {name}...")
        p.terminate()
    sys.exit(0)

signal.signal(signal.SIGINT, shutdown)
signal.signal(signal.SIGTERM, shutdown)

if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    services_dir = os.path.join(base, "services")

    print("=" * 60)
    print("  🚨 SMART CITY EMERGENCY DISPATCH SYSTEM")
    print("  Distributed Microservices Launcher")
    print("=" * 60)
    print()
    print("Starting core services...")

    start_service(os.path.join(services_dir, "ambulance_service.py"),  name="Ambulance Service  (port 5001)")
    time.sleep(1)
    start_service(os.path.join(services_dir, "hospital_service.py"),   name="Hospital Service   (port 5002)")
    time.sleep(1)
    start_service(os.path.join(services_dir, "incident_service.py"),   name="Incident Generator (port 5003)")
    time.sleep(1)

    print("\nStarting coordinator cluster (Bully Algorithm)...")
    start_service(os.path.join(services_dir, "coordinator_service.py"),
                  ["--port", "5004", "--node-id", "3", "--peers", "5005,5006"],
                  name="Coordinator Node 3 (port 5004) [highest priority]")
    time.sleep(0.5)
    start_service(os.path.join(services_dir, "coordinator_service.py"),
                  ["--port", "5005", "--node-id", "2", "--peers", "5004,5006"],
                  name="Coordinator Node 2 (port 5005)")
    time.sleep(0.5)
    start_service(os.path.join(services_dir, "coordinator_service.py"),
                  ["--port", "5006", "--node-id", "1", "--peers", "5004,5005"],
                  name="Coordinator Node 1 (port 5006) [lowest priority]")
    time.sleep(2)

    print("\nStarting API Gateway...")
    start_service(os.path.join(base, "api_gateway.py"), name="API Gateway        (port 5010)")
    time.sleep(2)

    print("\n" + "=" * 60)
    print("  ✅ ALL SERVICES RUNNING")
    print("=" * 60)
    print()
    print("  Service Endpoints:")
    print("  ├── Ambulance Service:   http://localhost:5001")
    print("  ├── Hospital Service:    http://localhost:5002")
    print("  ├── Incident Generator:  http://localhost:5003")
    print("  ├── Coordinator Node 3:  http://localhost:5004  ← highest priority")
    print("  ├── Coordinator Node 2:  http://localhost:5005")
    print("  ├── Coordinator Node 1:  http://localhost:5006")
    print("  └── API Gateway:         http://localhost:5010")
    print()
    print("  Dashboard: Open emergency_dashboard.html in your browser")
    print("  Press Ctrl+C to stop all services")
    print()

    # Keep alive
    while True:
        time.sleep(1)
        # Check if any process died
        for name, p in processes:
            if p.poll() is not None:
                print(f"⚠️  {name} exited with code {p.returncode}")
