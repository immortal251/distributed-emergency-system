"""
Incident Generator Service - Generates emergency events for Mumbai smart city
Runs independently on port 5003
"""
import random
import threading
import time
import uuid
from datetime import datetime
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# Mumbai bounding box
MUMBAI_LAT_MIN, MUMBAI_LAT_MAX = 18.95, 19.15
MUMBAI_LNG_MIN, MUMBAI_LNG_MAX = 72.80, 72.95

INCIDENT_TYPES = [
    {"type": "CARDIAC_ARREST",  "priority": 1, "color": "#FF2D2D", "icon": "❤️"},
    {"type": "ROAD_ACCIDENT",   "priority": 1, "color": "#FF6B00", "icon": "🚗"},
    {"type": "FIRE_INJURY",     "priority": 1, "color": "#FF4500", "icon": "🔥"},
    {"type": "STROKE",          "priority": 2, "color": "#FF8C00", "icon": "🧠"},
    {"type": "TRAUMA",          "priority": 2, "color": "#FFA500", "icon": "🩹"},
    {"type": "DROWNING",        "priority": 1, "color": "#1E90FF", "icon": "🌊"},
    {"type": "FALL_INJURY",     "priority": 3, "color": "#FFD700", "icon": "⚠️"},
    {"type": "RESPIRATORY",     "priority": 2, "color": "#9370DB", "icon": "🫁"},
    {"type": "OVERDOSE",        "priority": 2, "color": "#DC143C", "icon": "💊"},
    {"type": "INDUSTRIAL_ACC",  "priority": 1, "color": "#8B0000", "icon": "🏭"},
]

MUMBAI_LOCATIONS = [
    ("Bandra", 19.0544, 72.8405), ("Andheri", 19.1136, 72.8697),
    ("Juhu", 19.0996, 72.8264),   ("Colaba", 18.9067, 72.9081),
    ("Dadar", 19.0178, 72.8478),  ("Malad", 19.1860, 72.8484),
    ("Kurla", 19.0650, 72.8777),  ("Thane", 19.2183, 72.9781),
    ("Borivali", 19.2288, 72.8567),("Lower Parel", 18.9985, 72.8310),
    ("Worli", 19.0176, 72.8156),  ("Powai", 19.1176, 72.9060),
    ("Vile Parle", 19.0990, 72.8479),("Santacruz", 19.0822, 72.8404),
    ("Chembur", 19.0522, 72.8993),
]

incidents = {}
auto_generate = False
generation_interval = 15  # seconds
lock = threading.Lock()


def generate_incident():
    inc_type = random.choice(INCIDENT_TYPES)
    loc = random.choice(MUMBAI_LOCATIONS)
    # Add small jitter to location
    lat = loc[1] + random.uniform(-0.005, 0.005)
    lng = loc[2] + random.uniform(-0.005, 0.005)

    incident_id = f"INC-{str(uuid.uuid4())[:8].upper()}"
    incident = {
        "id": incident_id,
        "type": inc_type["type"],
        "priority": inc_type["priority"],
        "color": inc_type["color"],
        "icon": inc_type["icon"],
        "location": loc[0],
        "lat": round(lat, 6),
        "lng": round(lng, 6),
        "status": "pending",
        "caller": f"+91-{random.randint(7000000000, 9999999999)}",
        "description": f"{inc_type['type'].replace('_', ' ').title()} reported at {loc[0]}",
        "created_at": datetime.now().isoformat(),
        "assigned_ambulance": None,
        "assigned_hospital": None,
        "resolved_at": None,
    }
    return incident


def auto_generator():
    """Background thread to auto-generate incidents"""
    while True:
        time.sleep(generation_interval)
        if auto_generate:
            with lock:
                incident = generate_incident()
                incidents[incident["id"]] = incident
                print(f"[INCIDENT GEN] New incident: {incident['id']} - {incident['type']} at {incident['location']}")


@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "incident_generator", "port": 5003,
                    "auto_generate": auto_generate, "interval": generation_interval,
                    "timestamp": datetime.now().isoformat()})


@app.route("/incidents")
def get_incidents():
    with lock:
        status_filter = request.args.get("status")
        result = list(incidents.values())
        if status_filter:
            result = [i for i in result if i["status"] == status_filter]
        return jsonify(sorted(result, key=lambda x: x["created_at"], reverse=True))


@app.route("/incidents/pending")
def get_pending():
    with lock:
        pending = [i for i in incidents.values() if i["status"] == "pending"]
        return jsonify(pending)


@app.route("/incidents/<inc_id>")
def get_incident(inc_id):
    with lock:
        if inc_id in incidents:
            return jsonify(incidents[inc_id])
        return jsonify({"error": "Not found"}), 404


@app.route("/incidents/generate", methods=["POST"])
def manual_generate():
    with lock:
        incident = generate_incident()
        incidents[incident["id"]] = incident
        return jsonify(incident), 201


@app.route("/incidents/<inc_id>/update", methods=["POST"])
def update_incident(inc_id):
    data = request.json
    with lock:
        if inc_id not in incidents:
            return jsonify({"error": "Not found"}), 404
        incidents[inc_id].update(data)
        if data.get("status") == "resolved":
            incidents[inc_id]["resolved_at"] = datetime.now().isoformat()
        return jsonify(incidents[inc_id])


@app.route("/config", methods=["POST"])
def config():
    global auto_generate, generation_interval
    data = request.json
    if "auto_generate" in data:
        auto_generate = data["auto_generate"]
    if "interval" in data:
        generation_interval = data["interval"]
    return jsonify({"auto_generate": auto_generate, "interval": generation_interval})


@app.route("/stats")
def stats():
    with lock:
        total = len(incidents)
        by_status = {}
        by_type = {}
        for i in incidents.values():
            by_status[i["status"]] = by_status.get(i["status"], 0) + 1
            by_type[i["type"]] = by_type.get(i["type"], 0) + 1
        return jsonify({
            "total": total,
            "by_status": by_status,
            "by_type": by_type,
            "auto_generate": auto_generate,
            "interval_seconds": generation_interval
        })


if __name__ == "__main__":
    # Seed with some initial incidents
    with lock:
        for _ in range(3):
            inc = generate_incident()
            incidents[inc["id"]] = inc

    #t = threading.Thread(target=auto_generator, daemon=True)
    
    print("🚨 Incident Generator Service starting on port 5003...")
    app.run(host="0.0.0.0", port=5003, debug=False)
