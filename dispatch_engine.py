"""
AmbuLink PFE 2026-2027 - ING-01: Intelligent Dispatch and Routing Engine
Assigns 10 dummy emergency calls to 5 ambulances in Tunis, Tunisia,
using real road-network routing (OSRM) so ambulances follow actual streets
without jumping over buildings, and generates an interactive animated
simulation (tunis_simulation.html) plus a static plot (dispatch_map.png).
"""

from dataclasses import dataclass, field
import json
import math
import requests
import matplotlib.pyplot as plt


PRIORITY_WEIGHTS = {
    "CRITICAL": 3,
    "URGENT": 2,
    "STANDARD": 1,
}

PLOT_COLORS = {
    "CRITICAL": "#d62728",
    "URGENT": "#ff7f0e",
    "STANDARD": "#2ca02c",
}

AVERAGE_SPEED_KMH = 40.0
SERVICE_TIME_MIN = 15.0  # Assumed on-scene + handover time per call
EARTH_RADIUS_KM = 6371.0
OSRM_URL = "https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"


@dataclass
class Ambulance:
    id: str
    lat: float
    lon: float
    zone: str
    available_at: float = 0.0
    last_pos: tuple = field(init=False)
    segments: list = field(default_factory=list)  # List of route leg dicts for animation

    def __post_init__(self):
        self.last_pos = (self.lat, self.lon)


@dataclass
class EmergencyCall:
    id: str
    lat: float
    lon: float
    priority: str  # CRITICAL, URGENT, STANDARD
    zone: str
    reported_at: float = 0.0  # Minutes from t=0


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Fallback great-circle distance in km."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_road_route(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float, list[list[float]]]:
    """
    Query OSRM for real road distance (km), duration (min), and street geometry
    [[lat, lon], ...]. Falls back to Haversine if OSRM is unreachable.
    """
    url = OSRM_URL.format(lat1=lat1, lon1=lon1, lat2=lat2, lon2=lon2)
    try:
        resp = requests.get(url, timeout=6)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("routes"):
                route = data["routes"][0]
                dist_km = route["distance"] / 1000.0
                dur_min = route["duration"] / 60.0
                # GeoJSON is [lon, lat]; convert to [lat, lon] for Leaflet
                coords = [[pt[1], pt[0]] for pt in route["geometry"]["coordinates"]]
                return dist_km, dur_min, coords
    except requests.RequestException:
        pass

    dist_km = haversine_distance(lat1, lon1, lat2, lon2)
    dur_min = (dist_km / AVERAGE_SPEED_KMH) * 60.0
    return dist_km, dur_min, [[lat1, lon1], [lat2, lon2]]


def assign_calls(ambulances: list[Ambulance], calls: list[EmergencyCall]) -> list[dict]:
    """
    Assign each emergency call to the ambulance that minimizes road-network ETA.
    Calls are processed by priority (CRITICAL -> URGENT -> STANDARD), then report time.
    """
    sorted_calls = sorted(
        calls,
        key=lambda c: (-PRIORITY_WEIGHTS[c.priority], c.reported_at),
    )

    assignments = []
    for call in sorted_calls:
        best_amb = None
        best_eta = float("inf")
        best_dist = 0.0
        best_coords = []
        best_depart = 0.0

        for amb in ambulances:
            last_lat, last_lon = amb.last_pos
            dist_km, dur_min, coords = get_road_route(last_lat, last_lon, call.lat, call.lon)
            depart_at = max(amb.available_at, call.reported_at)
            eta = depart_at + dur_min

            if eta < best_eta:
                best_eta = eta
                best_amb = amb
                best_dist = dist_km
                best_coords = coords
                best_depart = depart_at

        best_amb.last_pos = (call.lat, call.lon)
        best_amb.available_at = best_eta + SERVICE_TIME_MIN
        best_amb.segments.append({
            "call_id": call.id,
            "priority": call.priority,
            "depart_min": round(best_depart, 2),
            "arrive_min": round(best_eta, 2),
            "coords": best_coords,
        })

        assignments.append({
            "call_id": call.id,
            "priority": call.priority,
            "zone": call.zone,
            "call_coords": (call.lat, call.lon),
            "ambulance_id": best_amb.id,
            "distance_km": round(best_dist, 2),
            "eta_min": round(best_eta, 1),
            "response_time_min": round(best_eta - call.reported_at, 1),
        })

    return assignments


def build_simulation_html(
    ambulances: list[Ambulance],
    calls: list[EmergencyCall],
    assignments: list[dict],
    output_path: str = "tunis_simulation.html",
) -> None:
    """Generate an interactive, animated Leaflet simulation on Tunis roads."""
    sim_data = {
        "ambulances": [
            {
                "id": amb.id,
                "lat": amb.lat,
                "lon": amb.lon,
                "zone": amb.zone,
                "segments": amb.segments,
            }
            for amb in ambulances
        ],
        "calls": [
            {
                "id": c.id,
                "lat": c.lat,
                "lon": c.lon,
                "priority": c.priority,
                "zone": c.zone,
                "reported_at": c.reported_at,
            }
            for c in calls
        ],
        "assignments": assignments,
    }

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>AmbuLink ING-01 — Tunis Road Dispatch Simulation</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>
    body {{ margin: 0; font-family: system-ui, -apple-system, sans-serif; display: flex; height: 100vh; }}
    #map {{ flex: 1; height: 100%; }}
    #sidebar {{ width: 340px; background: #111827; color: #f9fafb; padding: 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }}
    h2 {{ margin: 0; font-size: 16px; color: #60a5fa; }}
    .controls {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    button {{ background: #2563eb; color: white; border: none; padding: 8px 12px; border-radius: 6px; cursor: pointer; font-weight: 600; }}
    button:hover {{ background: #1d4ed8; }}
    button.secondary {{ background: #374151; }}
    .clock {{ font-size: 20px; font-weight: 700; font-variant-numeric: tabular-nums; }}
    .log-item {{ background: #1f2937; padding: 8px 10px; border-radius: 6px; font-size: 12px; border-left: 4px solid #6b7280; }}
    .CRITICAL {{ border-left-color: #ef4444; }}
    .URGENT {{ border-left-color: #f97316; }}
    .STANDARD {{ border-left-color: #22c55e; }}
  </style>
</head>
<body>
  <div id="map"></div>
  <div id="sidebar">
    <h2>AmbuLink ING-01: Tunis Dispatch</h2>
    <div class="clock" id="clock">t = 0.0 min</div>
    <div class="controls">
      <button id="playBtn">Play</button>
      <button id="pauseBtn" class="secondary">Pause</button>
      <button id="resetBtn" class="secondary">Reset</button>
      <button id="speedBtn" class="secondary">Speed: 5x</button>
    </div>
    <div style="font-size:12px;color:#9ca3af;">Real Tunis road-network routing (OSRM). Emergencies pop up at their report time.</div>
    <div id="log" style="display:flex;flex-direction:column;gap:8px;"></div>
  </div>

  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const SIM = {json.dumps(sim_data)};
    const COLORS = ["#3b82f6", "#a855f7", "#ec4899", "#14b8a6", "#eab308"];
    const PRIO_COLOR = {{ CRITICAL: "#ef4444", URGENT: "#f97316", STANDARD: "#22c55e" }};

    const map = L.map("map").setView([36.815, 10.18], 12);
    const esri = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{{z}}/{{y}}/{{x}}", {{
      attribution: "Tiles &copy; Esri",
      maxZoom: 19
    }}).addTo(map);
    const osm = L.tileLayer("https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png", {{
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19
    }});
    L.control.layers({{ "Esri Street Map": esri, "OpenStreetMap": osm }}).addTo(map);

    const ambMarkers = {{}};
    SIM.ambulances.forEach((amb, idx) => {{
      const color = COLORS[idx % COLORS.length];
      amb.segments.forEach(seg => {{
        L.polyline(seg.coords, {{ color, weight: 3, opacity: 0.45, dashArray: "6 6" }}).addTo(map);
      }});
      ambMarkers[amb.id] = L.circleMarker([amb.lat, amb.lon], {{
        radius: 9, color: "#000", weight: 2, fillColor: color, fillOpacity: 1
      }}).bindTooltip(amb.id, {{ permanent: true, direction: "top" }}).addTo(map);
    }});

    const callMarkers = {{}};
    const loggedCalls = new Set();
    let t = 0;
    let running = false;
    let speed = 5; // sim minutes per real second? scaled below

    function interpolate(coords, frac) {{
      if (!coords || coords.length === 0) return null;
      if (frac <= 0) return coords[0];
      if (frac >= 1) return coords[coords.length - 1];
      const idx = frac * (coords.length - 1);
      const i = Math.floor(idx);
      const r = idx - i;
      const p1 = coords[i], p2 = coords[Math.min(i + 1, coords.length - 1)];
      return [p1[0] + (p2[0] - p1[0]) * r, p1[1] + (p2[1] - p1[1]) * r];
    }}

    function update(dt) {{
      t += dt * speed * 0.25;
      document.getElementById("clock").textContent = `t = ${{t.toFixed(1)}} min`;

      // Pop up calls dynamically
      SIM.calls.forEach(c => {{
        if (t >= c.reported_at && !callMarkers[c.id]) {{
          callMarkers[c.id] = L.circleMarker([c.lat, c.lon], {{
            radius: 8, color: "#000", weight: 1.5, fillColor: PRIO_COLOR[c.priority], fillOpacity: 0.95
          }}).bindPopup(`<b>${{c.id}}</b> (${{c.priority}})<br>${{c.zone}}`).addTo(map);

          const a = SIM.assignments.find(x => x.call_id === c.id);
          if (a && !loggedCalls.has(c.id)) {{
            loggedCalls.add(c.id);
            const div = document.createElement("div");
            div.className = `log-item ${{c.priority}}`;
            div.innerHTML = `<b>${{c.id}}</b> [${{c.priority}}] — ${{c.zone}}<br>Dispatched: <b>${{a.ambulance_id}}</b> | ${{a.distance_km}} km | ETA: ${{a.eta_min}} min`;
            document.getElementById("log").prepend(div);
          }}
        }}
      }});

      // Move ambulances along road segments
      SIM.ambulances.forEach(amb => {{
        let pos = [amb.lat, amb.lon];
        for (const seg of amb.segments) {{
          if (t >= seg.arrive_min) {{
            pos = seg.coords[seg.coords.length - 1];
          }} else if (t >= seg.depart_min) {{
            const frac = (t - seg.depart_min) / Math.max(0.01, seg.arrive_min - seg.depart_min);
            pos = interpolate(seg.coords, frac);
            break;
          }} else {{
            break;
          }}
        }}
        ambMarkers[amb.id].setLatLng(pos);
      }});
    }}

    let lastTime = null;
    function loop(ts) {{
      if (running) {{
        if (lastTime !== null) update((ts - lastTime) / 1000);
        lastTime = ts;
      }} else {{
        lastTime = null;
      }}
      requestAnimationFrame(loop);
    }}
    requestAnimationFrame(loop);

    document.getElementById("playBtn").onclick = () => {{ running = true; }};
    document.getElementById("pauseBtn").onclick = () => {{ running = false; }};
    document.getElementById("speedBtn").onclick = (e) => {{
      speed = speed === 5 ? 10 : speed === 10 ? 1 : 5;
      e.target.textContent = `Speed: ${{speed}}x`;
    }};
    document.getElementById("resetBtn").onclick = () => {{
      running = false;
      t = 0;
      document.getElementById("clock").textContent = "t = 0.0 min";
      document.getElementById("log").innerHTML = "";
      loggedCalls.clear();
      Object.values(callMarkers).forEach(m => map.removeLayer(m));
      for (const k in callMarkers) delete callMarkers[k];
      SIM.ambulances.forEach(amb => ambMarkers[amb.id].setLatLng([amb.lat, amb.lon]));
    }};
  </script>
</body>
</html>
"""
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)


def plot_dispatch_map(
    ambulances: list[Ambulance],
    calls: list[EmergencyCall],
    output_path: str = "dispatch_map.png",
) -> None:
    """Visualize road-following routes on a static lat/lon plot."""
    fig, ax = plt.subplots(figsize=(10, 8))
    route_colors = ["#1f77b4", "#9467bd", "#8c564b", "#e377c2", "#17becf"]

    for idx, amb in enumerate(ambulances):
        color = route_colors[idx % len(route_colors)]
        for seg_idx, seg in enumerate(amb.segments):
            lons = [pt[1] for pt in seg["coords"]]
            lats = [pt[0] for pt in seg["coords"]]
            label = f"{amb.id} route" if seg_idx == 0 else None
            ax.plot(lons, lats, linewidth=2.0, color=color, alpha=0.85, label=label)

        ax.scatter(amb.lon, amb.lat, marker="s", s=140, color=color, edgecolors="black", zorder=5)
        ax.text(amb.lon + 0.002, amb.lat + 0.002, amb.id, fontsize=9, fontweight="bold", zorder=6)

    plotted_priorities = set()
    for call in calls:
        label = call.priority if call.priority not in plotted_priorities else None
        plotted_priorities.add(call.priority)
        ax.scatter(
            call.lon, call.lat, marker="o", s=110,
            color=PLOT_COLORS[call.priority], edgecolors="black", zorder=5, label=label,
        )
        ax.text(call.lon + 0.002, call.lat - 0.003, call.id, fontsize=8.5, zorder=6)

    ax.set_title("AmbuLink ING-01: Tunis Road-Network Dispatch (OSRM)", fontsize=13, fontweight="bold")
    ax.set_xlabel("Longitude (°E)")
    ax.set_ylabel("Latitude (°N)")
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1), borderaxespad=0)
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close(fig)


def main() -> None:
    ambulances = [
        Ambulance("AMB-1", 36.8002, 10.1860, "Centre Ville"),
        Ambulance("AMB-2", 36.8190, 10.1350, "Le Bardo"),
        Ambulance("AMB-3", 36.8580, 10.1930, "Ariana"),
        Ambulance("AMB-4", 36.8340, 10.2350, "Les Berges du Lac"),
        Ambulance("AMB-5", 36.7530, 10.2220, "Ben Arous"),
    ]

    calls = [
        EmergencyCall("CALL-01", 36.8065, 10.1815, "CRITICAL", "Bab Bhar", reported_at=0.0),
        EmergencyCall("CALL-02", 36.8420, 10.1680, "URGENT", "El Menzah", reported_at=1.0),
        EmergencyCall("CALL-03", 36.8760, 10.3250, "STANDARD", "La Marsa", reported_at=2.0),
        EmergencyCall("CALL-04", 36.8120, 10.1450, "CRITICAL", "Bardo", reported_at=2.5),
        EmergencyCall("CALL-05", 36.8510, 10.2650, "URGENT", "Lac 2", reported_at=3.0),
        EmergencyCall("CALL-06", 36.7850, 10.1750, "CRITICAL", "El Ouardia", reported_at=4.0),
        EmergencyCall("CALL-07", 36.8280, 10.1150, "STANDARD", "Manouba", reported_at=5.0),
        EmergencyCall("CALL-08", 36.7620, 10.2380, "URGENT", "Megrine", reported_at=6.0),
        EmergencyCall("CALL-09", 36.8650, 10.1820, "STANDARD", "Ennasr", reported_at=7.0),
        EmergencyCall("CALL-10", 36.8490, 10.2050, "CRITICAL", "Charguia", reported_at=8.0),
    ]

    assignments = assign_calls(ambulances, calls)

    print(f"{'Call':<8} {'Priority':<10} {'Zone':<14} {'Ambulance':<10} {'Road(km)':<10} {'ETA(min)':<10} {'Resp(min)':<10}")
    print("-" * 78)
    for a in assignments:
        print(
            f"{a['call_id']:<8} {a['priority']:<10} {a['zone']:<14} "
            f"{a['ambulance_id']:<10} {a['distance_km']:<10} {a['eta_min']:<10} {a['response_time_min']:<10}"
        )

    build_simulation_html(ambulances, calls, assignments, "tunis_simulation.html")
    plot_dispatch_map(ambulances, calls, "dispatch_map.png")
    print("\nSaved interactive simulation to tunis_simulation.html")
    print("Saved static plot to dispatch_map.png")


if __name__ == "__main__":
    main()
