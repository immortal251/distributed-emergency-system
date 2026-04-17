"""
Ambulance Service - Microservice for managing ambulance fleet
Runs independently on port 5001
"""
import json
import math
import random
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# In-memory ambulance data (decentralized - no shared memory)
ambulances = {
    "AMB-001": {"id": "AMB-001", "name": "Alpha Unit",   "lat": 19.0760, "lng": 72.8777, "status": "available", "crew": "Dr. Sharma",    "speed_kmh": 80, "last_updated": datetime.now().isoformat()},
    "AMB-002": {"id": "AMB-002", "name": "Bravo Unit",   "lat": 19.0896, "lng": 72.8656, "status": "available", "crew": "Dr. Patel",     "speed_kmh": 75, "last_updated": datetime.now().isoformat()},
    "AMB-003": {"id": "AMB-003", "name": "Charlie Unit", "lat": 19.0544, "lng": 72.9005, "status": "available", "crew": "Dr. Mehta",     "speed_kmh": 85, "last_updated": datetime.now().isoformat()},
    "AMB-004": {"id": "AMB-004", "name": "Delta Unit",   "lat": 19.1136, "lng": 72.8697, "status": "available", "crew": "Dr. Singh",     "speed_kmh": 70, "last_updated": datetime.now().isoformat()},
    "AMB-005": {"id": "AMB-005", "name": "Echo Unit",    "lat": 19.0330, "lng": 72.8516, "status": "available", "crew": "Dr. Verma",     "speed_kmh": 78, "last_updated": datetime.now().isoformat()},
}

dispatch_log = []
lock = threading.Lock()


def simulate_movement():
    """Simulate ambulances moving around the city"""
    while True:
        time.sleep(5)
        with lock:
            for amb_id, amb in ambulances.items():
                if amb["status"] == "available":
                    # Small random drift
                    amb["lat"] += random.uniform(-0.002, 0.002)
                    amb["lng"] += random.uniform(-0.002, 0.002)
                    amb["last_updated"] = datetime.now().isoformat()
                elif amb["status"] == "dispatched":
                    # Move toward target if it exists
                    if "target_lat" in amb:
                        dlat = amb["target_lat"] - amb["lat"]
                        dlng = amb["target_lng"] - amb["lng"]
                        dist = math.sqrt(dlat**2 + dlng**2)
                        if dist < 0.005:
                            # Arrived
                            if amb.get("phase") == "to_incident":
                                amb["phase"] = "to_hospital"
                                amb["target_lat"] = amb.get("hospital_lat", amb["lat"])
                                amb["target_lng"] = amb.get("hospital_lng", amb["lng"])
                            else:
                                amb["status"] = "available"
                                amb.pop("target_lat", None)
                                amb.pop("target_lng", None)
                                amb.pop("phase", None)
                        else:
                            speed = 0.008
                            amb["lat"] += (dlat / dist) * speed
                            amb["lng"] += (dlng / dist) * speed
                    amb["last_updated"] = datetime.now().isoformat()


@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "ambulance", "port": 5001, "timestamp": datetime.now().isoformat()})


@app.route("/ambulances")
def get_ambulances():
    with lock:
        return jsonify(list(ambulances.values()))


@app.route("/ambulances/available")
def get_available():
    with lock:
        available = [a for a in ambulances.values() if a["status"] == "available"]
        return jsonify(available)


@app.route("/ambulances/<amb_id>")
def get_ambulance(amb_id):
    with lock:
        if amb_id in ambulances:
            return jsonify(ambulances[amb_id])
        return jsonify({"error": "Not found"}), 404


@app.route("/ambulances/<amb_id>/dispatch", methods=["POST"])
def dispatch_ambulance(amb_id):
    data = request.json
    with lock:
        if amb_id not in ambulances:
            return jsonify({"error": "Ambulance not found"}), 404
        amb = ambulances[amb_id]
        if amb["status"] != "available":
            return jsonify({"error": "Ambulance not available"}), 409

        amb["status"] = "dispatched"
        amb["incident_id"] = data.get("incident_id")
        amb["target_lat"] = data.get("incident_lat", amb["lat"])
        amb["target_lng"] = data.get("incident_lng", amb["lng"])
        amb["hospital_lat"] = data.get("hospital_lat")
        amb["hospital_lng"] = data.get("hospital_lng")
        amb["phase"] = "to_incident"
        amb["dispatched_at"] = datetime.now().isoformat()

        entry = {
            "timestamp": datetime.now().isoformat(),
            "ambulance_id": amb_id,
            "incident_id": data.get("incident_id"),
            "action": "dispatched"
        }
        dispatch_log.append(entry)

        return jsonify({"success": True, "ambulance": amb, "log": entry})


@app.route("/ambulances/<amb_id>/release", methods=["POST"])
def release_ambulance(amb_id):
    with lock:
        if amb_id in ambulances:
            ambulances[amb_id]["status"] = "available"
            ambulances[amb_id].pop("incident_id", None)
            return jsonify({"success": True})
        return jsonify({"error": "Not found"}), 404


@app.route("/dispatch_log")
def get_dispatch_log():
    return jsonify(dispatch_log[-50:])


@app.route("/stats")
def get_stats():
    with lock:
        total = len(ambulances)
        available = sum(1 for a in ambulances.values() if a["status"] == "available")
        dispatched = sum(1 for a in ambulances.values() if a["status"] == "dispatched")
        return jsonify({
            "total": total, "available": available,
            "dispatched": dispatched, "utilization": round(dispatched / total * 100, 1)
        })


if __name__ == "__main__":
    t = threading.Thread(target=simulate_movement, daemon=True)
    t.start()
    print("🚑 Ambulance Service starting on port 5001...")
    app.run(host="0.0.0.0", port=5001, debug=False)
