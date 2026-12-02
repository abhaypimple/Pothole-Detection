"""Edge node: YOLOv8 pothole detection + GPS tagging + offline-safe uploads."""
import argparse, sqlite3, threading, time, json
import cv2, requests, yaml
from ultralytics import YOLO

class SimGPS:
    def __init__(s, c): s.lat, s.lon = c["start"]; s.step = c["step_m"] / 111320
    def read(s): s.lat += s.step; return s.lat, s.lon

class SerialGPS:
    def __init__(s, c):
        import serial, pynmea2
        s.p, s.n = serial.Serial(c["port"], c["baud"], timeout=1), pynmea2; s.last = None
    def read(s):
        try:
            m = s.n.parse(s.p.readline().decode(errors="ignore"))
            if getattr(m, "latitude", 0): s.last = (m.latitude, m.longitude)
        except Exception: pass
        return s.last

class Outbox:
    """Local SQLite queue: detections survive network loss and are sent later."""
    def __init__(s):
        s.db = sqlite3.connect("outbox.db", check_same_thread=False); s.lock = threading.Lock()
        s.db.execute("create table if not exists q(id integer primary key, body text)")
    def put(s, d):
        with s.lock: s.db.execute("insert into q(body) values(?)", (json.dumps(d),)); s.db.commit()
    def batch(s):
        with s.lock: return s.db.execute("select id, body from q order by id limit 20").fetchall()
    def drop(s, i):
        with s.lock: s.db.execute("delete from q where id=?", (i,)); s.db.commit()

def sender(box, cfg):
    while True:
        for i, body in box.batch():
            try:
                r = requests.post(cfg["server_url"] + "/api/events", data=body, timeout=3,
                                  headers={"X-API-Key": cfg["api_key"], "Content-Type": "application/json"})
                if r.status_code < 500: box.drop(i)
            except requests.RequestException:
                time.sleep(5); break
        time.sleep(0.5)

def severity(ratio):
    return "high" if ratio > 0.06 else "medium" if ratio > 0.02 else "low"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--config", default="edge/config.yaml")
    cfg = yaml.safe_load(open(ap.parse_args().config))
    model = YOLO(cfg["model"])
    gps = SerialGPS(cfg["gps"]) if cfg["gps"]["mode"] == "serial" else SimGPS(cfg["gps"])
    box = Outbox(); threading.Thread(target=sender, args=(box, cfg), daemon=True).start()
    src = cfg["source"]; cap = cv2.VideoCapture(int(src) if str(src).isdigit() else src)
    n, last = 0, 0
    while cap.isOpened():
        ok, frame = cap.read()
        if not ok: break
        n += 1
        if n % cfg["frame_skip"]: continue
        pos = gps.read()
        r = model.predict(frame, imgsz=cfg["imgsz"], conf=cfg["conf"], verbose=False)[0]
        H, W = frame.shape[:2]
        best = None
        for b in r.boxes:
            x1, y1, x2, y2 = b.xyxy[0].tolist()
            ratio = (x2 - x1) * (y2 - y1) / (W * H)
            if not best or ratio > best[0]: best = (ratio, float(b.conf[0]))
        if best and pos and time.time() - last > cfg["cooldown_s"]:
            last = time.time()
            box.put({"device_id": cfg["device_id"], "lat": pos[0], "lon": pos[1],
                     "severity": severity(best[0]), "confidence": best[1], "ts": last})
            print(f"pothole {severity(best[0])} conf={best[1]:.2f} @ {pos[0]:.6f},{pos[1]:.6f}")
        if cfg["show"]:
            cv2.imshow("edge", r.plot())
            if cv2.waitKey(1) == 27: break
    cap.release(); cv2.destroyAllWindows()

if __name__ == "__main__": main()
