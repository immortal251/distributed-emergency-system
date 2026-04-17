"""
Hospital Service - Microservice for managing hospital resources
Runs independently on port 5002
"""
import random
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

hospitals = {
    "HOSP-001": {
        "id": "HOSP-001", "name": "Lilavati Hospital",
        "lat": 19.0544, "lng": 72.8272,
        "total_beds": 200, "available_beds": 45,
        "icu_beds": 20, "icu_available": 5,
        "specialties": ["Trauma", "Cardiac", "Neuro"],
        "status": "accepting", "last_updated": datetime.now().isoformat()
    },
    "HOSP-002": {
        "id": "HOSP-002", "name": "Kokilaben Hospital",
        "lat": 19.1136, "lng": 72.8274,
        "total_beds": 350, "available_beds": 120,
        "icu_beds": 40, "icu_available": 12,
        "specialties": ["Trauma", "Burns", "Orthopedic"],
        "status": "accepting", "last_updated": datetime.now().isoformat()
    },
    "HOSP-003": {
        "id": "HOSP-003", "name": "Hinduja Hospital",
        "lat": 19.0176, "lng": 72.8562,
        "total_beds": 280, "available_beds": 30,
        "icu_beds": 30, "icu_available": 2,
        "specialties": ["Cardiac", "Neuro", "Pediatric"],
        "status": "limited", "last_updated": datetime.now().isoformat()
    },
    "HOSP-004": {
        "id": "HOSP-004", "name": "Fortis Hospital",
        "lat": 19.0900, "lng": 72.9200,
        "total_beds": 300, "available_beds": 80,
        "icu_beds": 35, "icu_available": 8,
        "specialties": ["Trauma", "Cardiac", "Oncology"],
        "status": "accepting", "last_updated": datetime.now().isoformat()
    },
    "HOSP-005": {
        "id": "HOSP-005", "name": "Breach Candy Hospital",
        "lat": 18.9820, "lng": 72.8086,
        "total_beds": 150, "available_beds": 15,
        "icu_beds": 15, "icu_available": 1,
        "specialties": ["General", "Orthopedic"],
        "status": "critical", "last_updated": datetime.now().isoformat()
    },
}

admission_log = []
lock = threading.Lock()


def simulate_bed_changes():
    """Simulate patient admissions and discharges"""
    while True:
        time.sleep(8)
        with lock:
            for h in hospitals.values():
                # Random admit/discharge
                change = random.randint(-3, 3)
                h["available_beds"] = max(0, min(h["total_beds"], h["available_beds"] + change))
                icu_change = random.randint(-1, 1)
                h["icu_available"] = max(0, min(h["icu_beds"], h["icu_available"] + icu_change))

                ratio = h["available_beds"] / h["total_beds"]
                if ratio < 0.1:
                    h["status"] = "critical"
                elif ratio < 0.25:
                    h["status"] = "limited"
                else:
                    h["status"] = "accepting"
                h["last_updated"] = datetime.now().isoformat()


@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "hospital", "port": 5002, "timestamp": datetime.now().isoformat()})


@app.route("/hospitals")
def get_hospitals():
    with lock:
        return jsonify(list(hospitals.values()))


@app.route("/hospitals/available")
def get_available():
    with lock:
        available = [h for h in hospitals.values() if h["available_beds"] > 0]
        return jsonify(available)


@app.route("/hospitals/<hosp_id>")
def get_hospital(hosp_id):
    with lock:
        if hosp_id in hospitals:
            return jsonify(hospitals[hosp_id])
        return jsonify({"error": "Not found"}), 404


@app.route("/hospitals/<hosp_id>/admit", methods=["POST"])
def admit_patient(hosp_id):
    data = request.json
    with lock:
        if hosp_id not in hospitals:
            return jsonify({"error": "Hospital not found"}), 404
        h = hospitals[hosp_id]
        if h["available_beds"] <= 0:
            return jsonify({"error": "No beds available"}), 409

        h["available_beds"] -= 1
        use_icu = data.get("icu_required", False)
        if use_icu and h["icu_available"] > 0:
            h["icu_available"] -= 1

        ratio = h["available_beds"] / h["total_beds"]
        if ratio < 0.1:
            h["status"] = "critical"
        elif ratio < 0.25:
            h["status"] = "limited"
        h["last_updated"] = datetime.now().isoformat()

        entry = {
            "timestamp": datetime.now().isoformat(),
            "hospital_id": hosp_id,
            "incident_id": data.get("incident_id"),
            "icu": use_icu,
            "remaining_beds": h["available_beds"]
        }
        admission_log.append(entry)
        return jsonify({"success": True, "hospital": h, "log": entry})


@app.route("/admission_log")
def get_log():
    return jsonify(admission_log[-50:])


@app.route("/stats")
def get_stats():
    with lock:
        total_beds = sum(h["total_beds"] for h in hospitals.values())
        available = sum(h["available_beds"] for h in hospitals.values())
        accepting = sum(1 for h in hospitals.values() if h["status"] == "accepting")
        return jsonify({
            "total_hospitals": len(hospitals),
            "accepting": accepting,
            "total_beds": total_beds,
            "available_beds": available,
            "occupancy_rate": round((total_beds - available) / total_beds * 100, 1)
        })


if __name__ == "__main__":
    t = threading.Thread(target=simulate_bed_changes, daemon=True)
    t.start()
    print("🏥 Hospital Service starting on port 5002...")
    app.run(host="0.0.0.0", port=5002, debug=False)
