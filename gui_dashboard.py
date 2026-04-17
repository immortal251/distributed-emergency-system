import tkinter as tk
from tkmacosx import Button as MacButton
import requests
import threading
import time

API = "http://localhost:5010"
INCIDENT_API = "http://localhost:5003"

BG   = "#0a0c10"
CARD = "#151921"
TEXT = "#e8eaf0"

class Dashboard:
    def __init__(self, root):
        self.root = root
        self.root.title("NEXUS DISPATCH")
        self.root.geometry("1400x800")
        self.root.configure(bg=BG)

        # HEADER
        header = tk.Frame(root, bg="#0f1218", height=50)
        header.pack(fill="x")

        self.status = tk.Label(header, text="● SYSTEM OPERATIONAL",
                               fg="#00d46a", bg="#0f1218", font=("Arial", 12, "bold"))
        self.status.pack(side="left", padx=10)

        self.leader = tk.Label(header, text="Leader: --",
                               fg="#f5a623", bg="#0f1218", font=("Arial", 12))
        self.leader.pack(side="right", padx=10)

        # MAIN
        main = tk.Frame(root, bg=BG)
        main.pack(fill="both", expand=True)

        # LEFT PANEL
        left = tk.Frame(main, bg=CARD, width=300)
        left.pack(side="left", fill="y", padx=10, pady=10)

        tk.Label(left, text="INCIDENT QUEUE", fg=TEXT, bg=CARD).pack(pady=5)
        self.inc_list = tk.Listbox(left, bg="#020617", fg=TEXT)
        self.inc_list.pack(fill="both", expand=True)

        # CENTER MAP
        center = tk.Frame(main, bg=CARD)
        center.pack(side="left", fill="both", expand=True, padx=10, pady=10)

        self.canvas = tk.Canvas(center, bg="#020617")
        self.canvas.pack(fill="both", expand=True)

        tk.Label(center, text="🔴 Incident   🔵 Ambulance   🟢 Hospital",
                 fg=TEXT, bg=CARD).pack()

        # RIGHT PANEL
        right = tk.Frame(main, bg=CARD, width=300)
        right.pack(side="right", fill="y", padx=10, pady=10)

        tk.Label(right, text="CONTROLS", fg=TEXT, bg=CARD).pack(pady=5)

        self.make_button(right, "🚨 New Incident",  "#b22222", self.generate_incident)
        self.make_button(right, "💥 Fail Leader",   "#1a7a30", self.fail_leader)

        tk.Label(right, text="AMBULANCES", fg=TEXT, bg=CARD).pack(pady=5)
        self.amb_list = tk.Listbox(right, bg="#020617", fg=TEXT)
        self.amb_list.pack(fill="x")

        tk.Label(right, text="HOSPITALS", fg=TEXT, bg=CARD).pack(pady=5)
        self.hosp_list = tk.Listbox(right, bg="#020617", fg=TEXT)
        self.hosp_list.pack(fill="x")

        threading.Thread(target=self.refresh_loop, daemon=True).start()

    def make_button(self, parent, text, color, command):
        btn = MacButton(
            parent,
            text=text,
            command=command,
            bg=color,
            fg="white",
            activebackground=color,
            activeforeground="white",
            borderless=1,
            font=("Arial", 11, "bold"),
            cursor="hand2",
        )
        btn.pack(fill="x", padx=10, pady=6)

    def fetch(self):
        try:
            return requests.get(f"{API}/dashboard/overview", timeout=0.5).json()
        except:
            return None

    def to_xy(self, lat, lng, min_lat, max_lat, min_lng, max_lng, W, H, PAD=40):
        """Normalize lat/lng to canvas pixel coordinates."""
        lat_range = max_lat - min_lat or 0.01
        lng_range = max_lng - min_lng or 0.01
        x = PAD + (lng - min_lng) / lng_range * (W - 2 * PAD)
        y = PAD + (max_lat - lat) / lat_range * (H - 2 * PAD)  # flip y so north is up
        return int(x), int(y)

    def update(self, data):
        if not data:
            self.status.config(text="● SYSTEM OFFLINE", fg="red")
            self.leader.config(text="Leader: --")
            return

        self.status.config(text="● SYSTEM OPERATIONAL", fg="#00d46a")

        leader = data.get("leader")
        if leader and isinstance(leader, dict) and leader.get("node_id") is not None:
            self.leader.config(text=f"Leader: Node {leader['node_id']}")
        elif data.get("leader_id") is not None:
            self.leader.config(text=f"Leader: Node {data['leader_id']}")
        else:
            self.leader.config(text="Leader: --")

        # INCIDENT LIST
        self.inc_list.delete(0, tk.END)
        for i in data.get("incidents", []):
            self.inc_list.insert(tk.END, f"{i['type']} - {i['status']}")

        # AMBULANCES
        self.amb_list.delete(0, tk.END)
        for a in data.get("ambulances", []):
            self.amb_list.insert(tk.END, f"{a['id']} - {a['status']}")

        # HOSPITALS
        self.hosp_list.delete(0, tk.END)
        for h in data.get("hospitals", []):
            self.hosp_list.insert(tk.END, f"{h['name']} - Beds:{h['available_beds']}")

        # MAP — dynamic coordinate normalization
        self.canvas.delete("all")

        hospitals  = data.get("hospitals", [])
        incidents  = data.get("incidents", [])
        ambulances = data.get("ambulances", [])

        # Collect all lat/lng values to compute bounds
        all_lats = (
            [h["lat"] for h in hospitals] +
            [i["lat"] for i in incidents] +
            [a["lat"] for a in ambulances]
        )
        all_lngs = (
            [h["lng"] for h in hospitals] +
            [i["lng"] for i in incidents] +
            [a["lng"] for a in ambulances]
        )

        if not all_lats:
            return

        min_lat, max_lat = min(all_lats), max(all_lats)
        min_lng, max_lng = min(all_lngs), max(all_lngs)

        # Add a small padding margin to bounds so edge points aren't clipped
        lat_margin = (max_lat - min_lat) * 0.15 or 0.005
        lng_margin = (max_lng - min_lng) * 0.15 or 0.005
        min_lat -= lat_margin
        max_lat += lat_margin
        min_lng -= lng_margin
        max_lng += lng_margin

        W = self.canvas.winfo_width() or 800
        H = self.canvas.winfo_height() or 600

        # Draw hospitals
        for h in hospitals:
            x, y = self.to_xy(h["lat"], h["lng"], min_lat, max_lat, min_lng, max_lng, W, H)
            self.canvas.create_oval(x - 8, y - 8, x + 8, y + 8, outline="green", width=2)
            self.canvas.create_text(x, y + 14, text=h["name"], fill="green",
                                    font=("Arial", 7), anchor="n")

        # Draw incidents
        for i in incidents:
            x, y = self.to_xy(i["lat"], i["lng"], min_lat, max_lat, min_lng, max_lng, W, H)
            if i["status"] == "pending":
                color = "red"
            elif i["status"] == "assigned":
                color = "yellow"
            elif i["status"] == "picked_up":
                color = "orange"
            else:
                continue
            self.canvas.create_oval(x - 5, y - 5, x + 5, y + 5, fill=color)

        # Draw ambulances
        for a in ambulances:
            x, y = self.to_xy(a["lat"], a["lng"], min_lat, max_lat, min_lng, max_lng, W, H)
            color = "orange" if a["status"] == "dispatched" else "blue"
            self.canvas.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill=color)

    def refresh_loop(self):
        while True:
            data = self.fetch()
            self.root.after(0, self.update, data)
            time.sleep(1)

    def generate_incident(self):
        try:
            requests.post(f"{INCIDENT_API}/incidents/generate", timeout=1)
        except:
            print("Incident service down")

    def fail_leader(self):
        data = self.fetch()
        if data and data.get("leader"):
            leader  = data["leader"]
            node_id = leader.get("node_id")
            if node_id is not None:
                try:
                    requests.post(f"{API}/coordinator/{node_id}/fail", timeout=1)
                except:
                    print("Leader failure triggered")


if __name__ == "__main__":
    root = tk.Tk()
    Dashboard(root)
    root.mainloop()