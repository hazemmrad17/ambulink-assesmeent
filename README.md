# AmbuLink PFE 2026–2027 — ING-01: Intelligent Dispatch & Routing Engine

A Python dispatch and routing prototype that assigns **10 dummy emergency calls** to **5 ambulances** across **Tunis, Tunisia**, using real road-network routing (**OSRM**) so ambulances follow actual streets without cutting through buildings.

## Usage

```bash
pip install -r requirements.txt
python dispatch_engine.py
python -m http.server 8000
```

Then open `http://localhost:8000/tunis_simulation.html` in your browser and click **Play** to watch emergencies pop up dynamically and ambulances drive along Tunis streets.

![Dispatch Map](dispatch_map.png)

## Dispatch Logic (Criteria, Limits & Improvements)

1. **Criteria:** Calls are sorted by **medical priority** (`CRITICAL` > `URGENT` > `STANDARD`) and then by **report timestamp**. For each call, the engine queries OSRM for real road distance and travel time from each ambulance's last location, selecting the ambulance that minimizes **Estimated Time of Arrival (ETA)** (`max(available_at, reported_at) + road_travel_time`).
2. **State Update:** Once assigned, the ambulance's position moves to the call's coordinates and its availability is incremented by a 15-minute on-scene/handover duration.
3. **Limits:** This greedy heuristic optimizes locally per call rather than globally across all 10 calls; OSRM uses free-flow speeds without live traffic congestion, and hospital transport legs are omitted.
4. **Possible Improvements:** Formulate global assignment as a **Vehicle Routing Problem with Time Windows (VRPTW)** or **MILP** optimization, integrate live traffic speeds, model hospital drop-off trips, and support dynamic re-dispatching when new critical calls arrive.
