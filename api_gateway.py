"""
API Gateway Service - Aggregates all microservices for the dashboard
Runs on port 5010
Provides a unified REST API for the monitoring dashboard
"""
import math
import threading
import time
import uuid
import random
from datetime import datetime
import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# ─── Service Registry ─────────────────────────────────────────────────────────
SERVICES = {
    "ambulance":  {"url": "http://localhost:5001", "port": 5001, "name": "Ambulance Service",  "status": "unknown"},
    "hospital":   {"url": "http://localhost:5002", "port": 5002, "name": "Hospital Service",   "status": "unknown"},
    "incident":   {"url": "http://localhost:5003", "port": 5003, "name": "Incident Generator", "status": "unknown"},
    "coordinator_3": {"url": "http://localhost:5004", "port": 5004, "name": "Coordinator Node 3", "status": "unknown", "node_id": 3},
    "coordinator_2": {"url": "http://localhost:5005", "port": 5005, "name": "Coordinator Node 2", "status": "unknown", "node_id": 2},
    "coordinator_1": {"url": "http://localhost:5006", "port": 5006, "name": "Coordinator Node 1", "status": "unknown", "node_id": 1},
}

service_health_cache = {}
system_events = []
lock = threading.Lock()

# ─── Helpers ──────────────────────────────────────────────────────────────────
def safe_get(url, timeout=3):
    try:
        r = requests.get(url, timeout=timeout)
        return r.json(), r.status_code
    except Exception as e:
        return {"error": str(e)}, 503


def safe_post(url, data, timeout=5):
    try:
        r = requests.post(url, json=data, timeout=timeout)
        return r.json(), r.status_code
    except Exception as e:
        return {"error": str(e)}, 503


def add_event(event_type, message, severity="info", data=None):
    event = {
        "id": str(uuid.uuid4())[:8],
        "type": event_type,
        "message": message,
        "severity": severity,
        "data": data,
        "timestamp": datetime.now().isoformat(),
    }
    with lock:
        system_events.append(event)
        if len(system_events) > 200:
            system_events.pop(0)
    return event


def haversine(lat1, lng1, lat2, lng2):
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))


# ─── Health Monitor ───────────────────────────────────────────────────────────
def monitor_services():
    prev_statuses = {}
    while True:
        time.sleep(5)
        for svc_key, svc in SERVICES.items():
            try:
                r = requests.get(f"{svc['url']}/health", timeout=2)
                data = r.json()
                new_status = "healthy"
                with lock:
                    service_health_cache[svc_key] = {**svc, **data, "status": "healthy", "last_checked": datetime.now().isoformat()}
            except Exception:
                new_status = "unreachable"
                with lock:
                    service_health_cache[svc_key] = {**svc, "status": "unreachable", "last_checked": datetime.now().isoformat()}

            if prev_statuses.get(svc_key) != new_status:
                if new_status == "unreachable":
                    add_event("SERVICE_DOWN", f"{svc['name']} is unreachable!", "error", {"service": svc_key})
                else:
                    if prev_statuses.get(svc_key) == "unreachable":
                        add_event("SERVICE_RECOVERED", f"{svc['name']} is back online", "success", {"service": svc_key})
                prev_statuses[svc_key] = new_status


# ─── Routes ───────────────────────────────────────────────────────────────────
@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "api_gateway", "port": 5010, "timestamp": datetime.now().isoformat()})


@app.route("/dashboard/overview")
def dashboard_overview():
    """Single endpoint that aggregates all data for the dashboard"""
    overview = {}

    # Ambulances
    amb_data, _ = safe_get("http://localhost:5001/ambulances")
    amb_stats, _ = safe_get("http://localhost:5001/stats")
    overview["ambulances"] = amb_data if isinstance(amb_data, list) else []
    overview["ambulance_stats"] = amb_stats if "error" not in amb_stats else {}

    # Hospitals
    hosp_data, _ = safe_get("http://localhost:5002/hospitals")
    hosp_stats, _ = safe_get("http://localhost:5002/stats")
    overview["hospitals"] = hosp_data if isinstance(hosp_data, list) else []
    overview["hospital_stats"] = hosp_stats if "error" not in hosp_stats else {}

    # Incidents
    inc_data, _ = safe_get("http://localhost:5003/incidents")
    inc_stats, _ = safe_get("http://localhost:5003/stats")
    overview["incidents"] = inc_data[:30] if isinstance(inc_data, list) else []
    overview["incident_stats"] = inc_stats if "error" not in inc_stats else {}

    # Coordinator cluster state
    cluster_info = []
    leader_info = None
    for svc_key, svc in SERVICES.items():
        if "coordinator" in svc_key:
            try:
                r = requests.get(f"{svc['url']}/state", timeout=2)
                node_state = r.json()
                node_state["status"] = "alive" if node_state.get("alive", True) else "dead"
                cluster_info.append(node_state)
                if node_state.get("is_leader") and node_state.get("alive", True):
                    leader_info = node_state
            except Exception:
                cluster_info.append({"node_id": svc.get("node_id"), "port": svc["port"], "status": "unreachable"})

    overview["cluster"] = cluster_info
    overview["leader"] = leader_info

    # Dispatch history
    dispatch_hist = []
    for svc_key in ["coordinator_3", "coordinator_2", "coordinator_1"]:
        svc = SERVICES[svc_key]
        try:
            state = requests.get(f"{svc['url']}/state", timeout=1).json()
            if not state.get("alive", True):
                continue

            hist, _ = safe_get(f"{svc['url']}/dispatch/history")
            if isinstance(hist, list):
                dispatch_hist.extend(hist)

        except:
            continue
    dispatch_hist.sort(key=lambda x: x.get("dispatched_at", ""), reverse=True)
    overview["dispatch_history"] = dispatch_hist[:20]

    # Service health
    with lock:
        overview["service_health"] = dict(service_health_cache)

    # System events
    with lock:
        overview["events"] = system_events[-30:]

    overview["timestamp"] = datetime.now().isoformat()
    # 🚨 CRITICAL FIX: ensure system health

    if not leader_info:
        return jsonify({
            "status": "election_in_progress",
            "message": "Leader election in progress",
           
    }), 200
    return jsonify(overview)


@app.route("/services/health")
def services_health():
    with lock:
        return jsonify(service_health_cache)


@app.route("/events")
def get_events():
    limit = int(request.args.get("limit", 50))
    with lock:
        return jsonify(system_events[-limit:])


@app.route("/dispatch/trigger", methods=["POST"])
def trigger_dispatch():
    """Trigger dispatch via the active leader coordinator"""
    # Find leader
    leader_url = None
    for svc_key in ["coordinator_3", "coordinator_2", "coordinator_1"]:
        svc = SERVICES[svc_key]
        try:
            r = requests.get(f"{svc['url']}/state", timeout=2)
            node_state = r.json()
            if node_state.get("is_leader"):
                leader_url = svc["url"]
                break
        except Exception:
            continue

    if not leader_url:
        # Fallback: try first reachable coordinator
        for svc_key in ["coordinator_3", "coordinator_2", "coordinator_1"]:
            svc = SERVICES[svc_key]
            try:
                requests.get(f"{svc['url']}/health", timeout=2)
                leader_url = svc["url"]
                break
            except Exception:
                continue

    if not leader_url:
        return jsonify({"error": "No coordinator available"}), 503

    result, code = safe_post(f"{leader_url}/dispatch/manual", {})
    if "error" not in result:
        add_event("DISPATCH", f"Dispatched {result.get('ambulance_name')} to {result.get('hospital_name')}", "success", result)
    return jsonify(result), code


@app.route("/incidents/generate", methods=["POST"])
def generate_incident():
    result, code = safe_post("http://localhost:5003/incidents/generate", {})
    if "error" not in result:
        add_event("INCIDENT", f"New incident: {result.get('type')} at {result.get('location')}", "warning", result)
    return jsonify(result), code


@app.route("/coordinator/<int:node_id>/fail", methods=["POST"])
def simulate_coordinator_fail(node_id):
    """Simulate coordinator failure for demo"""
    port_map = {3: 5004, 2: 5005, 1: 5006}
    port = port_map.get(node_id)
    if not port:
        return jsonify({"error": "invalid node_id"}), 400
    result, code = safe_post(f"http://localhost:{port}/simulate/fail", {})
    add_event("NODE_FAILURE", f"Coordinator Node {node_id} simulated failure!", "error", {"node_id": node_id})
    return jsonify(result), code


@app.route("/coordinator/<int:node_id>/recover", methods=["POST"])
def simulate_coordinator_recover(node_id):
    port_map = {3: 5004, 2: 5005, 1: 5006}
    port = port_map.get(node_id)
    if not port:
        return jsonify({"error": "invalid node_id"}), 400
    result, code = safe_post(f"http://localhost:{port}/simulate/recover", {})
    add_event("NODE_RECOVERY", f"Coordinator Node {node_id} is recovering", "success", {"node_id": node_id})
    return jsonify(result), code


@app.route("/stats/summary")
def summary_stats():
    amb_stats, _ = safe_get("http://localhost:5001/stats")
    hosp_stats, _ = safe_get("http://localhost:5002/stats")
    inc_stats, _ = safe_get("http://localhost:5003/stats")

    total_dispatches = 0
    for svc_key in ["coordinator_3", "coordinator_2", "coordinator_1"]:
        hist, _ = safe_get(f"{SERVICES[svc_key]['url']}/dispatch/history")
        if isinstance(hist, list):
            total_dispatches += len(hist)

    return jsonify({
        "ambulances": amb_stats,
        "hospitals": hosp_stats,
        "incidents": inc_stats,
        "total_dispatches": total_dispatches,
        "timestamp": datetime.now().isoformat(),
    })


if __name__ == "__main__":
    add_event("SYSTEM_START", "API Gateway initialized", "info")
    t = threading.Thread(target=monitor_services, daemon=True)
    t.start()
    print("🌐 API Gateway starting on port 5010...")
    app.run(host="0.0.0.0", port=5010, debug=False)
