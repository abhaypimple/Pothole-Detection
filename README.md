# Real-Time Pothole Detection with Edge Intelligence and Digital Twin

A camera on a vehicle runs a YOLOv8 detector **on the edge device**, tags each pothole with GPS and a
severity grade, and sends only small JSON events to a server. The server keeps a **digital twin** of the
road: every pothole is a live entity (suspected -> confirmed -> repaired), roads are scored by health,
and a web dashboard updates in real time.

```
 Camera + GPS --> [EDGE: YOLOv8 + severity + offline queue] --HTTP--> [SERVER: FastAPI + SQLite twin]
                                                                          |  WebSocket
                                                                          v
                                                               Live map dashboard (Leaflet)
```

| Part | What it does |
|---|---|
| `edge/detector.py` | Real-time detection, severity from box size, GPS tagging, SQLite outbox (works offline) |
| `server/app.py` | REST + WebSocket API, duplicate fusion (5 m radius), confirmation after 2 sightings, road-cell health |
| `server/static/index.html` | Live map, health overlay, list, "Mark repaired" |
| `tools/train.py` | Train/export your own pothole model |
| `tools/simulate_edge.py` | Fake detections to test without a camera |

## 1. Requirements
- Python 3.10+ (check: `python --version`)
- Server: any PC/laptop/VM. Edge: laptop with webcam, Raspberry Pi 4/5, or Jetson (optional)
- Optional: USB GPS (NMEA) for real coordinates; NVIDIA GPU for faster training
- Internet for first install (pip packages, model download, map tiles)

## 2. Installation
```bash
cd pothole-edge-twin
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# Machine running the twin server:
pip install -r requirements-server.txt
# Machine running the edge detector (can be the same machine):
pip install -r requirements-edge.txt
```
Linux only, if OpenCV complains: `sudo apt install -y libgl1`.

## 3. Quick test (no camera, no model) - 2 minutes
Terminal 1 (server):
```bash
export TWIN_API_KEY=change-me         # Windows PowerShell: $env:TWIN_API_KEY="change-me"
uvicorn server.app:app --host 0.0.0.0 --port 8000
```
Terminal 2:
```bash
python tools/simulate_edge.py
```
Open **http://localhost:8000**. Markers appear live; repeated sightings turn faint "suspected" markers
solid ("confirmed"); the right panel shows open count, high-severity count and network health.

## 4. Get a pothole model
**Option A - quick demo:** keep `model: yolov8n.pt` (generic COCO model, will NOT detect potholes; only proves the pipeline).

**Option B - train a real model (recommended):**
1. Download a YOLO-format pothole dataset (search "pothole detection" on Roboflow Universe or Kaggle; choose export format *YOLOv8*). It contains `data.yaml`, `train/`, `valid/`.
2. Train:
   ```bash
   python tools/train.py --data path/to/data.yaml --epochs 50 --device 0   # --device cpu if no GPU
   ```
3. Result: `runs/detect/pothole/weights/best.pt` (and `best.onnx`). Set it as `model:` in `edge/config.yaml`.
   Check the dataset licence before using it commercially.

## 5. Run the real system
1. Start the server (section 3, Terminal 1). Find its IP (`ipconfig` / `ip a`).
2. Edit `edge/config.yaml`: `server_url: http://<SERVER_IP>:8000`, `api_key`, `model`, `source`.
   - Test on a recorded road video first: `source: path/to/road.mp4`
   - Live camera: `source: 0`. Headless device: `show: false`.
3. Run the edge node:
   ```bash
   python edge/detector.py --config edge/config.yaml
   ```
   Console prints e.g. `pothole high conf=0.81 @ 12.971900,77.594600`. Press `Esc` in the preview window to stop.
4. Watch the dashboard update live.

**Real GPS:** plug in a USB NMEA receiver, set `gps.mode: serial`, `gps.port: /dev/ttyUSB0` (Windows: `COM3`), `gps.baud: 9600`.
Otherwise the simulated GPS walks north from `gps.start`; set `start` to your area (lat, lon).

## 6. Using the dashboard
- **Marker colour** = severity (yellow low, orange medium, red high). **Faint** = suspected (1 sighting), **solid** = confirmed (2+).
- Click a marker for details. **Mark repaired** removes it and raises the road cell's health.
- **Green/yellow/red squares** = road-cell health (100 minus penalties: low 2, medium 5, high 10). Use them to prioritise repair crews.
- API: `GET /api/potholes`, `GET /api/twin`, `POST /api/potholes/{id}/repair`, docs at `/docs`.

## 7. Edge deployment tips
- **Raspberry Pi:** use `yolov8n`, `imgsz: 320`, `frame_skip: 3`, and export NCNN: `yolo export model=best.pt format=ncnn`, then set `model: best_ncnn_model`.
- **Jetson:** `yolo export model=best.pt format=engine half=True` and use the `.engine` file.
- **Auto-start on boot:** create a systemd service that runs `venv/bin/python edge/detector.py`.
- **Offline-first:** if Wi-Fi/4G drops, events are queued in `outbox.db` and sent when the link returns.

## 8. How the intelligence is split
- **Edge:** inference, severity (box area / frame area: >6% high, >2% medium), GPS tagging, cooldown, buffering. Only ~200-byte events leave the device, never video.
- **Twin:** fuses detections within 5 m, tracks lifecycle, scores road cells, broadcasts changes.

## 9. Security & production
Change `TWIN_API_KEY` and `api_key`; serve behind HTTPS (nginx/Caddy); swap SQLite for PostgreSQL/PostGIS for many devices.

## 10. Troubleshooting
| Problem | Fix |
|---|---|
| `401 bad api key` | `api_key` in config must equal `TWIN_API_KEY` |
| Edge can't reach server | Use server LAN IP, open port 8000 in firewall, same network |
| No detections | Use a trained pothole model; lower `conf` to 0.3 |
| Camera won't open | Try `source: 1`, or give a video file |
| Blank map | Browser needs internet for Leaflet/OSM tiles |
| Slow FPS | Lower `imgsz`, raise `frame_skip`, use NCNN/TensorRT |

## 11. Ideas to extend
Accelerometer fusion (vibration spikes), depth/size estimation, MQTT instead of HTTP, repair-ticket integration, historical deterioration analytics.
