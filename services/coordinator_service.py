"""
Coordinator Service - Handles dispatch logic with Bully Algorithm leader election
Multiple instances can run; they elect a leader via Bully Algorithm
Runs on port 5004 (primary) or 5005/5006 (replicas)

Usage:
  python coordinator_service.py --port 5004 --node-id 3 --peers 5005,5006
  python coordinator_service.py --port 5005 --node-id 2 --peers 5004,5006
  python coordinator_service.py --port 5006 --node-id 1 --peers 5004,5005
"""
import os
import signal
import argparse
import math
import threading
import time
import uuid
from datetime import datetime
import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# ─── Configuration ───────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--port",    type=int, default=5004)
parser.add_argument("--node-id", type=int, default=3)
parser.add_argument("--peers",   type=str, default="5005,5006")
args, _ = parser.parse_known_args()

NODE_ID    = args.node_id
PORT       = args.port
PEER_PORTS = [int(p) for p in args.peers.split(",") if p]

# Peer port → node-id mapping.  Build it from the peer list + our own port so
# each node knows who is "higher ID" without recomputing on every election.
# Convention (matches the usage examples): port 5004→node 3, 5005→node 2, 5006→node 1
# i.e. the node with the highest --node-id wins the election.
# The mapping is keyed by port because that is what we communicate over.
ALL_PORTS   = sorted(PEER_PORTS + [PORT])                       # ascending
# Convention (matches usage examples): port 5004→node 3, 5005→node 2, 5006→node 1
# i.e. the HIGHEST port gets the LOWEST node-id, so we enumerate descending.
# In practice every node passes --node-id explicitly, so PEER_NODE_MAP is only a
# fallback used inside higher_peer_ports().
_n          = len(ALL_PORTS)
PEER_NODE_MAP = {p: (_n - i) for i, p in enumerate(ALL_PORTS)}  # port → node_id (descending)

def node_id_for_port(port):
    """Return the node-id for a given port (uses explicit mapping if known)."""
    return PEER_NODE_MAP.get(port, 0)

def higher_peer_ports():
    """
    Return peer ports whose node-id is strictly greater than ours.
    This is the canonical Bully Algorithm condition: only contact higher-priority nodes.
    """
    return [p for p in PEER_PORTS if node_id_for_port(p) > NODE_ID]


AMBULANCE_URL = "http://localhost:5001"
HOSPITAL_URL  = "http://localhost:5002"
INCIDENT_URL  = "http://localhost:5003"

# ─── State ───────────────────────────────────────────────────────────────────
state = {
    "node_id":            NODE_ID,
    "port":               PORT,
    "is_leader":          False,
    "leader_id":          None,
    "leader_port":        None,
    "election_ongoing":   False,
    "alive":              True,
    "last_heartbeat":     datetime.now().isoformat(),
    "heartbeat_count":    0,
    "election_count":     0,
    "last_election_time": 0,   # initialised here so it always lives inside state
}

dispatch_history = []
lock = threading.Lock()

# ─── Haversine Distance ───────────────────────────────────────────────────────
def haversine(lat1, lng1, lat2, lng2):
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi       = math.radians(lat2 - lat1)
    dlambda    = math.radians(lng2 - lng1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# ─── Bully Algorithm ─────────────────────────────────────────────────────────
def get_peer_url(port):
    return f"http://localhost:{port}"


def send_election_message(peer_port):
    try:
        r = requests.post(
            f"{get_peer_url(peer_port)}/election",
            json={"sender_id": NODE_ID, "sender_port": PORT},
            timeout=2,
        )
        return r.json()
    except Exception:
        return None


def send_coordinator_message(peer_port):
    try:
        requests.post(
            f"{get_peer_url(peer_port)}/coordinator",
            json={"leader_id": NODE_ID, "leader_port": PORT},
            timeout=2,
        )
    except Exception:
        pass


def start_election():
    """
    Bully Algorithm – correct implementation.

    1. Guard: skip if node is dead or an election just ran.
    2. Send ELECTION to every peer with a higher node-id.
    3. If ANY higher peer replies with its node-id (an OK), that peer takes over;
       we wait for a COORDINATOR message.
    4. If NO higher peer replies, we are the winner → broadcast COORDINATOR.
    5. If we got OKs but no COORDINATOR arrives within a timeout, retry.
    """
    # ── Guard: dead node or election storm protection ──────────────────────
    with lock:
        if not state["alive"]:
            return
        now = time.time()
        if now - state["last_election_time"] < 5:
            return                      # too soon – avoid storm
        state["last_election_time"]  = now
        state["election_ongoing"]    = True
        state["election_count"]     += 1
        election_no                  = state["election_count"]

    print(f"[NODE {NODE_ID}] 🗳️  Starting election #{election_no}")

    # ── Step 1: contact all higher-priority peers ──────────────────────────
    higher_peers = higher_peer_ports()

    if not higher_peers:
        # We already have the highest node-id → instant win
        _become_leader()
        return

    received_ok = False
    for peer_port in higher_peers:
        resp = send_election_message(peer_port)
        # A peer responds with its own node_id when it is alive and higher than us
        if resp is not None and resp.get("node_id", 0) > NODE_ID:
            received_ok = True
            print(f"[NODE {NODE_ID}] ✅ OK from Node {resp['node_id']} (port {peer_port})")

    # ── Step 2: decide outcome ─────────────────────────────────────────────
    if not received_ok:
        # No higher node is alive → we win
        _become_leader()
    else:
        # A higher node is alive; it will call start_election itself and
        # eventually broadcast a COORDINATOR message to everyone.
        # Wait for that message; if it never arrives, retry.
        print(f"[NODE {NODE_ID}] ⏳ Waiting for COORDINATOR from higher node…")
        time.sleep(7)           # give higher node time to finish its election

        with lock:
            leader_known = state["leader_id"] is not None
            state["election_ongoing"] = False

        if not leader_known:
            print(f"[NODE {NODE_ID}] ⚠️  No COORDINATOR received → retrying election")
            start_election()


def _become_leader():
    """Mark this node as leader and broadcast to all peers."""
    with lock:
        state["is_leader"]        = True
        state["leader_id"]        = NODE_ID
        state["leader_port"]      = PORT
        state["election_ongoing"] = False

    print(f"[NODE {NODE_ID}] 👑 ELECTED AS LEADER (port {PORT})")

    for peer_port in PEER_PORTS:
        send_coordinator_message(peer_port)


def check_leader_alive():
    """
    Heartbeat monitor – runs forever on a background thread.
    Detects leader failure and triggers a new election.
    """
    while True:
        time.sleep(3)

        with lock:
            is_leader   = state["is_leader"]
            leader_port = state["leader_port"]
            alive       = state["alive"]

        if not alive:
            continue        # we are simulating a failure – do nothing
        if is_leader:
            continue        # we ARE the leader – nothing to check

        if leader_port is None:
            # No leader known yet
            start_election()
            continue

        # ── Ping the current leader ────────────────────────────────────────
        leader_ok = False
        try:
            r = requests.get(f"{get_peer_url(leader_port)}/health", timeout=2)
            leader_ok = (r.status_code == 200)
        except Exception:
            pass

        if not leader_ok:
            # One retry before declaring the leader dead
            time.sleep(1)
            try:
                r = requests.get(f"{get_peer_url(leader_port)}/health", timeout=2)
                leader_ok = (r.status_code == 200)
            except Exception:
                pass

        if not leader_ok:
            print(f"[NODE {NODE_ID}] 🚨 Leader (port {leader_port}) CONFIRMED DEAD")
            with lock:
                state["leader_id"]   = None
                state["leader_port"] = None
            start_election()


# ─── Dispatch Logic ───────────────────────────────────────────────────────────
def compute_cost(ambulance, incident, hospital):
    d1 = haversine(ambulance["lat"], ambulance["lng"], incident["lat"], incident["lng"])
    d2 = haversine(incident["lat"], incident["lng"], hospital["lat"], hospital["lng"])
    priority_weight = 1.0 + (3 - incident.get("priority", 2)) * 0.2
    return (d1 + d2) * priority_weight


def simulate_transport(incident_id):
    time.sleep(5)
    try:
        requests.post(f"{INCIDENT_URL}/incidents/{incident_id}/update",
                      json={"status": "picked_up"}, timeout=3)
    except Exception:
        pass

    time.sleep(5)
    try:
        requests.post(f"{INCIDENT_URL}/incidents/{incident_id}/update",
                      json={"status": "completed"}, timeout=3)
    except Exception:
        pass


def do_dispatch(incident):
    try:
        amb_resp   = requests.get(f"{AMBULANCE_URL}/ambulances/available", timeout=5)
        ambulances = amb_resp.json()

        hosp_resp  = requests.get(f"{HOSPITAL_URL}/hospitals/available", timeout=5)
        hospitals  = hosp_resp.json()

        if not ambulances or not hospitals:
            return {"error": "resources unavailable"}

        best_cost = float("inf")
        best_amb  = None
        best_hosp = None

        for amb in ambulances:
            for hosp in hospitals:
                cost = compute_cost(amb, incident, hosp)
                if cost < best_cost:
                    best_cost = cost
                    best_amb  = amb
                    best_hosp = hosp

        requests.post(f"{AMBULANCE_URL}/ambulances/{best_amb['id']}/dispatch", json={
            "incident_id":  incident["id"],
            "incident_lat": incident["lat"],
            "incident_lng": incident["lng"],
            "hospital_lat": best_hosp["lat"],
            "hospital_lng": best_hosp["lng"],
        })

        requests.post(f"{HOSPITAL_URL}/hospitals/{best_hosp['id']}/admit",
                      json={"incident_id": incident["id"]})

        requests.post(f"{INCIDENT_URL}/incidents/{incident['id']}/update",
                      json={"status": "assigned"})

        threading.Thread(target=simulate_transport, args=(incident["id"],),
                         daemon=True).start()

        return {"status": "assigned", "incident_id": incident["id"]}

    except Exception as e:
        return {"error": str(e)}


def auto_dispatch_loop():
    """Automatically dispatch pending incidents if we are the leader."""
    while True:
        time.sleep(10)

        with lock:
            is_leader = state["is_leader"]
            alive     = state["alive"]

        if not alive or not is_leader:
            continue

        try:
            resp    = requests.get(f"{INCIDENT_URL}/incidents/pending", timeout=5)
            pending = resp.json()
            for incident in pending[:2]:
                print(f"[NODE {NODE_ID}] 🚀 Auto-dispatching {incident['id']}")
                do_dispatch(incident)
        except Exception:
            pass


# ─── Flask Routes ─────────────────────────────────────────────────────────────
@app.before_request
def check_alive():
    """
    Block all traffic to a 'dead' node – except /state (for the GUI) and
    /simulate/recover (so we can bring the node back).
    """
    if not state.get("alive", True):
        if request.path in ("/state", "/simulate/recover"):
            return None
        return ("", 503)


@app.route("/health")
def health():
    with lock:
        return jsonify({
            "status":    "healthy",
            "service":   "coordinator",
            "node_id":   NODE_ID,
            "port":      PORT,
            "is_leader": state["is_leader"],
            "leader_id": state["leader_id"],
            "timestamp": datetime.now().isoformat(),
        })


@app.route("/state")
def get_state():
    with lock:
        return jsonify(dict(state))


@app.route("/election", methods=["POST"])
def receive_election():
    """
    Receive an ELECTION message from a peer.

    Bully rule: if our node-id is higher, reply with our node-id (OK) and
    kick off our own election in the background.  Otherwise just acknowledge.
    """
    data      = request.json
    sender_id = data.get("sender_id", 0)
    print(f"[NODE {NODE_ID}] 📨 ELECTION from Node {sender_id}")

    if NODE_ID > sender_id:
        threading.Thread(target=start_election, daemon=True).start()
        return jsonify({"node_id": NODE_ID, "status": "ok"})

    return jsonify({"node_id": NODE_ID, "status": "acknowledged"})


@app.route("/coordinator", methods=["POST"])
def receive_coordinator():
    """Receive a COORDINATOR (leader announcement) message."""
    data        = request.json
    leader_id   = data.get("leader_id")
    leader_port = data.get("leader_port")

    with lock:
        state["leader_id"]        = leader_id
        state["leader_port"]      = leader_port
        state["is_leader"]        = (leader_id == NODE_ID)
        state["election_ongoing"] = False
        state["last_heartbeat"]   = datetime.now().isoformat()

    print(f"[NODE {NODE_ID}] 👑 New leader: Node {leader_id} on port {leader_port}")
    return jsonify({"status": "acknowledged"})


@app.route("/dispatch", methods=["POST"])
def dispatch():
    with lock:
        is_leader   = state["is_leader"]
        leader_port = state["leader_port"]

    if not is_leader:
        if leader_port:
            return jsonify({
                "error":       "not_leader",
                "redirect_to": f"http://localhost:{leader_port}/dispatch",
            }), 307
        return jsonify({"error": "no_leader_elected"}), 503

    incident = request.json
    result   = do_dispatch(incident)
    return jsonify(result)


@app.route("/dispatch/manual", methods=["POST"])
def dispatch_manual():
    try:
        resp    = requests.get(f"{INCIDENT_URL}/incidents/pending", timeout=5)
        pending = resp.json()
        if not pending:
            return jsonify({"error": "no_pending_incidents"}), 404
        result = do_dispatch(pending[0])
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/dispatch/history")
def get_history():
    with lock:
        return jsonify(dispatch_history[-50:])


@app.route("/cluster/peers")
def get_peers():
    peer_statuses = []
    for pp in PEER_PORTS:
        try:
            r = requests.get(f"{get_peer_url(pp)}/health", timeout=2)
            peer_statuses.append(r.json())
        except Exception:
            peer_statuses.append({"port": pp, "status": "unreachable"})
    with lock:
        return jsonify({"self": dict(state), "peers": peer_statuses})


@app.route("/simulate/fail", methods=["POST"])
def simulate_failure():
    print(f"[NODE {NODE_ID}] 💥 SIMULATING FAILURE")
    with lock:
        state["alive"]       = False
        state["is_leader"]   = False
        state["leader_id"]   = None
        state["leader_port"] = None
    return jsonify({"status": "failed"})


@app.route("/simulate/recover", methods=["POST"])
def simulate_recover():
    """Bring this node back online and re-enter the election."""
    with lock:
        state["alive"]              = True
        state["last_election_time"] = 0   # allow immediate election
    threading.Thread(target=start_election, daemon=True).start()
    return jsonify({"status": "recovering"})


# ─── Startup ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"🎯 Coordinator Node {NODE_ID} starting on port {PORT}")
    print(f"   Peers: {PEER_PORTS}")
    print(f"   Higher-priority peers: {higher_peer_ports()}")

    def delayed_start():
        time.sleep(3)
        start_election()

    threading.Thread(target=delayed_start,     daemon=True).start()
    threading.Thread(target=check_leader_alive, daemon=True).start()
    threading.Thread(target=auto_dispatch_loop, daemon=True).start()

    app.run(host="0.0.0.0", port=PORT, debug=False)