"""Send fake detections (no camera/GPU needed) to test the server + dashboard."""
import random, time, requests, sys
URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
lat, lon = 12.9716, 77.5946
spots = [(lat + i * 0.0004, lon + random.uniform(-.00005, .00005)) for i in range(10)]
while True:
    la, lo = random.choice(spots)
    r = requests.post(URL + "/api/events", headers={"X-API-Key": "change-me"}, json={
        "device_id": "sim-01", "lat": la + random.uniform(-1e-5, 1e-5), "lon": lo + random.uniform(-1e-5, 1e-5),
        "severity": random.choice(["low", "medium", "high"]), "confidence": round(random.uniform(.5, .95), 2)})
    print(r.status_code, r.json()["id"], r.json()["status"]); time.sleep(1.5)
