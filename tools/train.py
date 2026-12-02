"""Fine-tune YOLOv8 on a pothole dataset (YOLO format) and export for edge use."""
import argparse
from ultralytics import YOLO
ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True, help="path to dataset data.yaml")
ap.add_argument("--epochs", type=int, default=50)
ap.add_argument("--device", default="0", help="0 for GPU, cpu for CPU")
a = ap.parse_args()
m = YOLO("yolov8n.pt")
m.train(data=a.data, epochs=a.epochs, imgsz=640, batch=16, device=a.device, name="pothole")
best = YOLO("runs/detect/pothole/weights/best.pt")
best.export(format="onnx", imgsz=640)   # use format="ncnn" for Raspberry Pi
print("Done. Set model: runs/detect/pothole/weights/best.pt in edge/config.yaml")
