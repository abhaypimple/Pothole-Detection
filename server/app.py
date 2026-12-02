"""Digital-twin server: stores potholes as live entities, scores road-cell health, streams updates."""
import json, math, os, sqlite3, time
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

API_KEY = os.getenv("TWIN_API_KEY", "change-me")
RADIUS_M, CONFIRM_AT = 5.0, 2
WEIGHT = {"low": 2, "medium": 5, "high": 10}
RANK = {"low": 1, "medium": 2, "high": 3}
app = FastAPI(title="Pothole Digital Twin")
clients: list[WebSocket] = []

def db():
    c = sqlite3.connect("twin.db"); c.row_factory = sqlite3.Row
    c.execute("""create table if not exists potholes(id integer primary key, lat real, lon real,
      severity text, confidence real, sightings integer, status text, device text,
      first_seen real, last_seen real)""")
    return c

class Event(BaseModel):
    device_id: str; lat: float; lon: float
    severity: str = "low"; confidence: float = 0.5; ts: float | None = None

def dist_m(a, b, c, d):
    return math.hypot((c - a) * 111320, (d - b) * 111320 * math.cos(math.radians(a)))

async def push(msg):
    for w in clients[:]:
        try: await w.send_text(json.dumps(msg))
        except Exception: clients.remove(w)

@app.post("/api/events")
async def ingest(e: Event, x_api_key: str = Header(None)):
    if x_api_key != API_KEY: raise HTTPException(401, "bad api key")
    c = db(); now = e.ts or time.time()
    rows = c.execute("select * from potholes where status!='repaired'").fetchall()
    near = next((r for r in rows if dist_m(r["lat"], r["lon"], e.lat, e.lon) < RADIUS_M), None)
    if near:   # same pothole seen again -> fuse observations
        n = near["sightings"] + 1
        sev = e.severity if RANK[e.severity] > RANK[near["severity"]] else near["severity"]
        conf = (near["confidence"] * near["sightings"] + e.confidence) / n
        st = "confirmed" if n >= CONFIRM_AT else near["status"]
        c.execute("update potholes set sightings=?,severity=?,confidence=?,status=?,last_seen=? where id=?",
                  (n, sev, conf, st, now, near["id"])); pid = near["id"]
    else:
        pid = c.execute("insert into potholes(lat,lon,severity,confidence,sightings,status,device,first_seen,last_seen)"
                        " values(?,?,?,?,1,'suspected',?,?,?)",
                        (e.lat, e.lon, e.severity, e.confidence, e.device_id, now, now)).lastrowid
    c.commit(); row = dict(c.execute("select * from potholes where id=?", (pid,)).fetchone())
    await push({"type": "pothole", "data": row}); return row

@app.get("/api/potholes")
def potholes(status: str | None = None):
    q = "select * from potholes" + (" where status=?" if status else "")
    return [dict(r) for r in db().execute(q, (status,) if status else ())]

@app.post("/api/potholes/{pid}/repair")
async def repair(pid: int):
    c = db(); c.execute("update potholes set status='repaired' where id=?", (pid,)); c.commit()
    row = c.execute("select * from potholes where id=?", (pid,)).fetchone()
    if not row: raise HTTPException(404)
    await push({"type": "pothole", "data": dict(row)}); return dict(row)

@app.get("/api/twin")
def twin():
    """Road cells (~110 m grid) with a 0-100 health score derived from open potholes."""
    cells, rows = {}, db().execute("select * from potholes where status!='repaired'").fetchall()
    for r in rows:
        k = (round(r["lat"], 3), round(r["lon"], 3))
        cell = cells.setdefault(k, {"lat": k[0], "lon": k[1], "count": 0, "penalty": 0})
        cell["count"] += 1; cell["penalty"] += WEIGHT[r["severity"]]
    out = [{**v, "health": max(0, 100 - v["penalty"])} for v in cells.values()]
    return {"cells": out, "open": len(rows), "high": sum(r["severity"] == "high" for r in rows),
            "network_health": round(sum(c["health"] for c in out) / len(out), 1) if out else 100.0}

@app.websocket("/ws")
async def ws(w: WebSocket):
    await w.accept(); clients.append(w)
    try:
        while True: await w.receive_text()
    except WebSocketDisconnect:
        if w in clients: clients.remove(w)

@app.get("/")
def index(): return FileResponse("server/static/index.html")
app.mount("/static", StaticFiles(directory="server/static"), name="static")
