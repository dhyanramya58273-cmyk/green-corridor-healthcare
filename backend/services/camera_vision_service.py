"""
Phase D — Camera-Based Traffic Detection & Junction Monitoring Service
Green Corridor (Healthcare) — Bengaluru

Features:
- Auto-discovers compatible video files in `videos/` regardless of filename.
- Runs at most ONE background VideoStreamWorker per unique video file (zero
  redundant YOLO inference when the same video is assigned to multiple junctions).
- Optimized for CPU inference (Ryzen AI 7, 16 GB RAM): downscales 4K/HD frames to
  max width 640px, runs `yolo11n.pt` at `imgsz=416` at ~4 FPS, and auto-idles
  workers when no officer client is polling.
- ByteTrack persistent tracking prevents duplicate counting and differentiates
  moving vs stopped vehicles via centroid displacement history.
- Resets tracker state cleanly on continuous video loop restart.
- Explicitly marks all outputs as recorded demo footage (not live CCTV).
- Supports configurable approach ROIs and optional downstream ROIs (downstream
  occupancy is `None` unless a valid downstream ROI is configured).
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..core.config import ROOT_DIR
from .queue_clearance_service import queue_clearance_service
from .traffic_observation_store import TrafficObservationStore, observation_store

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
DEFAULT_VIDEO_DIR = ROOT_DIR / "videos"

# Standard COCO classes supported by yolo11n.pt
COCO_VEHICLE_CLASSES: Dict[int, str] = {
    2: "Cars",
    3: "Two-wheelers",
    5: "Buses",
    7: "Trucks",
}
SUPPORTED_VEHICLE_TYPES = ["Cars", "Two-wheelers", "Buses", "Trucks"]
UNSUPPORTED_VEHICLE_TYPES = ["Auto-rickshaws"]
APPROACHES = ("North", "South", "East", "West")

DEFAULT_JUNCTIONS: List[Dict[str, Any]] = [
    {"id": "JNC-BLR-01", "name": "Dairy Circle Junction", "corridor": "Hosur Road / Bannerghatta Road", "usable_lanes": 2},
    {"id": "JNC-BLR-02", "name": "Hudson Circle", "corridor": "Kasturba Road / Nrupathunga Road", "usable_lanes": 2},
    {"id": "JNC-BLR-03", "name": "Domlur Flyover Junction", "corridor": "HAL Old Airport Road / IRR", "usable_lanes": 2},
    {"id": "JNC-BLR-04", "name": "Silk Board Junction", "corridor": "Outer Ring Road / Hosur Road", "usable_lanes": 3},
    {"id": "JNC-BLR-05", "name": "Hebbal Flyover Junction", "corridor": "Bellary Road / Outer Ring Road", "usable_lanes": 3},
    {"id": "JNC-BLR-06", "name": "Mekhri Circle", "corridor": "Bellary Road / Jayamahal Road", "usable_lanes": 2},
]


@dataclass
class VideoFileInfo:
    filename: str
    path: str
    width: int
    height: int
    fps: float
    frame_count: int
    duration_sec: float
    readable: bool


@dataclass
class TrackedVehicle:
    track_id: int
    vehicle_class: str
    bbox_norm: Tuple[float, float, float, float]  # x1, y1, x2, y2 in [0, 1]
    centroid_norm: Tuple[float, float]
    is_stopped: bool
    speed_norm_per_sec: float
    confidence: float


@dataclass
class ApproachConfig:
    video_filename: Optional[str] = None
    roi: Optional[Tuple[float, float, float, float]] = None  # normalized [x1, y1, x2, y2]
    downstream_roi: Optional[Tuple[float, float, float, float]] = None


def _box_center_in_roi(
    cx: float, cy: float, roi: Tuple[float, float, float, float]
) -> bool:
    x1, y1, x2, y2 = roi
    return x1 <= cx <= x2 and y1 <= cy <= y2


def _resize_max_width(frame: np.ndarray, max_width: int = 640) -> np.ndarray:
    h, w = frame.shape[:2]
    if w <= max_width or w <= 0:
        return frame
    scale = max_width / float(w)
    new_h = max(2, int(round(h * scale)))
    return cv2.resize(frame, (max_width, new_h), interpolation=cv2.INTER_AREA)


class VideoStreamWorker:
    """
    Single background worker per unique video file.
    Runs YOLO + ByteTrack on downscaled frames and shares detections across
    all junction approaches assigned to this video.
    """

    def __init__(
        self,
        video_path: Path,
        *,
        model_name: str = "yolo11n.pt",
        target_fps: float = 4.0,
        imgsz: int = 416,
        idle_timeout_sec: float = 90.0,
    ) -> None:
        self.video_path = video_path
        self.filename = video_path.name
        self.model_name = model_name
        self.target_fps = max(1.0, min(target_fps, 10.0))
        self.imgsz = imgsz
        self.idle_timeout_sec = idle_timeout_sec

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._status: str = "STARTING"
        self._error: Optional[str] = None
        self._loop_count: int = 0
        self._frame_index: int = 0
        self._inference_ms: float = 0.0
        self._latest_detections: List[TrackedVehicle] = []
        self._latest_jpeg: Optional[bytes] = None
        self._latest_frame_shape: Tuple[int, int] = (0, 0)
        self._last_accessed_mono: float = time.monotonic()
        self._last_frame_mono: Optional[float] = None

        self._track_history: Dict[int, Deque[Tuple[float, float, float]]] = {}
        self._model: Any = None

    def touch(self) -> None:
        self._last_accessed_mono = time.monotonic()
        if self._thread is None or not self._thread.is_alive():
            if not self._stop_event.is_set():
                self.start()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._last_accessed_mono = time.monotonic()
            self._thread = threading.Thread(
                target=self._run_loop,
                name=f"cv-worker-{self.filename}",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)

    def _reset_tracking_state(self) -> None:
        self._track_history.clear()
        if self._model is not None and getattr(self._model, "predictor", None) is not None:
            self._model.predictor = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            from ultralytics import YOLO

            self._model = YOLO(self.model_name)
        return self._model

    def process_single_frame(self, frame_bgr: np.ndarray, now_mono: Optional[float] = None) -> List[TrackedVehicle]:
        """
        Downscales frame, runs YOLO + ByteTrack, updates moving/stopped history,
        renders annotations, and updates latest state. Useful both in the worker
        loop and in deterministic unit tests.
        """
        t0 = time.monotonic()
        ts_mono = now_mono if now_mono is not None else t0
        resized = _resize_max_width(frame_bgr, max_width=640)
        fh, fw = resized.shape[:2]

        model = self._ensure_model()
        results = model.track(
            resized,
            persist=True,
            tracker="bytetrack.yaml",
            classes=list(COCO_VEHICLE_CLASSES.keys()),
            imgsz=self.imgsz,
            conf=0.30,
            verbose=False,
        )

        detections: List[TrackedVehicle] = []
        active_ids = set()

        if results and len(results) > 0:
            boxes = results[0].boxes
            if boxes is not None and len(boxes) > 0:
                xyxy_list = boxes.xyxy.cpu().tolist()
                cls_list = boxes.cls.cpu().tolist()
                conf_list = boxes.conf.cpu().tolist()
                id_list = (
                    boxes.id.int().cpu().tolist()
                    if boxes.id is not None
                    else [-(i + 1) for i in range(len(xyxy_list))]
                )

                for xyxy, cls_id, conf, tid in zip(xyxy_list, cls_list, conf_list, id_list):
                    label = COCO_VEHICLE_CLASSES.get(int(cls_id))
                    if not label:
                        continue
                    x1, y1, x2, y2 = xyxy
                    x1n = max(0.0, min(1.0, x1 / fw))
                    y1n = max(0.0, min(1.0, y1 / fh))
                    x2n = max(0.0, min(1.0, x2 / fw))
                    y2n = max(0.0, min(1.0, y2 / fh))
                    cxn = (x1n + x2n) * 0.5
                    cyn = (y1n + y2n) * 0.5

                    tid_int = int(tid)
                    active_ids.add(tid_int)
                    hist = self._track_history.setdefault(tid_int, deque(maxlen=6))
                    hist.append((cxn, cyn, ts_mono))

                    speed_norm = 0.0
                    is_stopped = False
                    if len(hist) >= 2:
                        ox, oy, ot = hist[0]
                        dt = max(1e-3, ts_mono - ot)
                        dist = math.hypot(cxn - ox, cyn - oy)
                        speed_norm = dist / dt
                        is_stopped = speed_norm < 0.012
                    else:
                        # Single-frame detection: default moving until history accumulates
                        is_stopped = False

                    detections.append(
                        TrackedVehicle(
                            track_id=tid_int,
                            vehicle_class=label,
                            bbox_norm=(x1n, y1n, x2n, y2n),
                            centroid_norm=(cxn, cyn),
                            is_stopped=is_stopped,
                            speed_norm_per_sec=round(speed_norm, 4),
                            confidence=round(float(conf), 3),
                        )
                    )

        # Prune stale track histories to prevent memory growth
        stale_keys = [k for k in self._track_history if k not in active_ids]
        for k in stale_keys:
            if len(self._track_history) > 120:
                self._track_history.pop(k, None)

        annotated = self._annotate_frame(resized, detections)
        ok_enc, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
        jpeg_bytes = buf.tobytes() if ok_enc else None

        elapsed_ms = (time.monotonic() - t0) * 1000.0
        with self._lock:
            self._status = "RUNNING"
            self._error = None
            self._frame_index += 1
            self._inference_ms = round(elapsed_ms, 1)
            self._latest_detections = detections
            self._latest_frame_shape = (fw, fh)
            self._last_frame_mono = time.monotonic()
            if jpeg_bytes is not None:
                self._latest_jpeg = jpeg_bytes

        return detections

    def _annotate_frame(self, frame: np.ndarray, detections: List[TrackedVehicle]) -> np.ndarray:
        canvas = frame.copy()
        fh, fw = canvas.shape[:2]

        for d in detections:
            x1 = int(d.bbox_norm[0] * fw)
            y1 = int(d.bbox_norm[1] * fh)
            x2 = int(d.bbox_norm[2] * fw)
            y2 = int(d.bbox_norm[3] * fh)
            color = (0, 140, 255) if d.is_stopped else (34, 197, 94)  # BGR: orange=stopped, green=moving
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
            state_txt = "STOP" if d.is_stopped else "MOV"
            tag = f"#{d.track_id} {d.vehicle_class} [{state_txt}]"
            cv2.putText(
                canvas,
                tag,
                (x1, max(14, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                color,
                1,
                cv2.LINE_AA,
            )

        # Clear demo footage banner
        cv2.rectangle(canvas, (0, 0), (fw, 22), (15, 23, 42), -1)
        cv2.putText(
            canvas,
            f"DEMO FOOTAGE (NOT LIVE CCTV) | {self.filename} | Loop #{self._loop_count + 1}",
            (8, 15),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            (248, 250, 252),
            1,
            cv2.LINE_AA,
        )
        return canvas

    def _run_loop(self) -> None:
        if not self.video_path.exists():
            with self._lock:
                self._status = "ERROR"
                self._error = f"Video file not found: {self.filename}"
            return

        cap = cv2.VideoCapture(str(self.video_path))
        if not cap.isOpened():
            with self._lock:
                self._status = "ERROR"
                self._error = f"Unable to open video stream: {self.filename}"
            cap.release()
            return

        src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_stride = max(1, int(round(src_fps / self.target_fps)))
        interval_sec = 1.0 / self.target_fps

        try:
            while not self._stop_event.is_set():
                if (time.monotonic() - self._last_accessed_mono) > self.idle_timeout_sec:
                    with self._lock:
                        self._status = "IDLE"
                    break

                loop_start = time.monotonic()

                # Skip intermediate frames cleanly
                for _ in range(frame_stride - 1):
                    if not cap.grab():
                        break

                ret, frame = cap.read()
                if not ret or frame is None:
                    # Continuous looping with clean tracker reset
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    with self._lock:
                        self._loop_count += 1
                    self._reset_tracking_state()
                    ret, frame = cap.read()
                    if not ret or frame is None:
                        with self._lock:
                            self._status = "ERROR"
                            self._error = f"Failed to decode frames from {self.filename}"
                        break

                try:
                    self.process_single_frame(frame)
                except Exception as exc:
                    with self._lock:
                        self._status = "ERROR"
                        self._error = f"Inference error: {exc}"
                    time.sleep(0.5)

                elapsed = time.monotonic() - loop_start
                sleep_for = max(0.02, interval_sec - elapsed)
                self._stop_event.wait(sleep_for)
        finally:
            cap.release()

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            is_stale = (
                self._last_frame_mono is not None
                and (time.monotonic() - self._last_frame_mono) > 15.0
            )
            return {
                "filename": self.filename,
                "status": "STALE" if is_stale else self._status,
                "error": "Camera observation is stale" if is_stale else self._error,
                "is_stale": is_stale,
                "loop_count": self._loop_count,
                "frame_index": self._frame_index,
                "inference_ms": self._inference_ms,
                "detections": list(self._latest_detections),
                "jpeg": self._latest_jpeg,
            }


class CameraVisionService:
    """
    Coordinates video discovery, shared VideoStreamWorkers, junction/approach
    assignments, ROI evaluation, and structured observation logging.
    """

    def __init__(
        self,
        video_dir: Path = DEFAULT_VIDEO_DIR,
        obs_store: TrafficObservationStore = observation_store,
    ) -> None:
        self._video_dir = video_dir
        self._obs_store = obs_store
        self._lock = threading.Lock()
        self._workers: Dict[str, VideoStreamWorker] = {}
        self._discovered_cache: Dict[str, VideoFileInfo] = {}
        self._junctions: Dict[str, Dict[str, Any]] = {}
        self._assignments: Dict[str, Dict[str, ApproachConfig]] = {}
        self._init_defaults()

    def _init_defaults(self) -> None:
        self._junctions.clear()
        self._assignments.clear()
        for j in DEFAULT_JUNCTIONS:
            jid = j["id"]
            self._junctions[jid] = dict(j)
            self._assignments[jid] = {dir_name: ApproachConfig() for dir_name in APPROACHES}

        discovered = self.discover_videos()
        if discovered:
            first_vid = discovered[0].filename
            # Assign the same video to JNC-BLR-01 South and JNC-BLR-02 South
            # to demonstrate shared single-inference multi-junction support.
            self._assignments["JNC-BLR-01"]["South"] = ApproachConfig(
                video_filename=first_vid,
                roi=(0.0, 0.0, 1.0, 1.0),
                downstream_roi=None,
            )
            self._assignments["JNC-BLR-02"]["South"] = ApproachConfig(
                video_filename=first_vid,
                roi=(0.0, 0.0, 1.0, 1.0),
                downstream_roi=None,
            )
            if len(discovered) > 1:
                self._assignments["JNC-BLR-01"]["North"] = ApproachConfig(
                    video_filename=discovered[1].filename,
                    roi=(0.0, 0.0, 1.0, 1.0),
                    downstream_roi=None,
                )

    def discover_videos(self) -> List[VideoFileInfo]:
        if not self._video_dir.exists():
            self._discovered_cache = {}
            return []

        found: List[VideoFileInfo] = []
        cache: Dict[str, VideoFileInfo] = {}
        for p in sorted(self._video_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            cached = self._discovered_cache.get(p.name)
            if cached is not None:
                found.append(cached)
                cache[p.name] = cached
                continue

            cap = cv2.VideoCapture(str(p))
            readable = cap.isOpened()
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0) if readable else 0
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0) if readable else 0
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) if readable else 0.0
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) if readable else 0
            dur = round(frames / fps, 1) if (readable and fps > 0) else 0.0
            cap.release()

            info = VideoFileInfo(
                filename=p.name,
                path=str(p),
                width=w,
                height=h,
                fps=round(fps, 1),
                frame_count=frames,
                duration_sec=dur,
                readable=readable,
            )
            found.append(info)
            cache[p.name] = info

        self._discovered_cache = cache
        return found

    def _get_or_start_worker(self, video_filename: str, start_now: bool = True) -> Optional[VideoStreamWorker]:
        video_path = self._video_dir / video_filename
        if not video_path.exists():
            return None
        with self._lock:
            worker = self._workers.get(video_filename)
            if worker is None:
                worker = VideoStreamWorker(video_path)
                self._workers[video_filename] = worker
        if start_now:
            worker.touch()
        return worker

    def assign_approach(
        self,
        junction_id: str,
        approach: str,
        *,
        video_filename: Optional[str],
        roi: Optional[Tuple[float, float, float, float]] = None,
        downstream_roi: Optional[Tuple[float, float, float, float]] = None,
        start_worker: bool = True,
    ) -> Dict[str, Any]:
        if junction_id not in self._junctions:
            raise KeyError(f"Unknown junction: {junction_id}")
        if approach not in APPROACHES:
            raise ValueError(f"Invalid approach: {approach}")

        if video_filename is None or video_filename == "":
            self._assignments[junction_id][approach] = ApproachConfig(
                video_filename=None, roi=None, downstream_roi=None
            )
            return self.get_junction_state(junction_id, start_workers=False)

        # Verify file exists inside video_dir (prevent path traversal)
        safe_name = Path(video_filename).name
        target_path = self._video_dir / safe_name
        if not target_path.exists() or target_path.suffix.lower() not in VIDEO_EXTENSIONS:
            raise FileNotFoundError(f"Video not found: {safe_name}")

        effective_roi = roi if roi is not None else (0.0, 0.0, 1.0, 1.0)
        self._assignments[junction_id][approach] = ApproachConfig(
            video_filename=safe_name,
            roi=effective_roi,
            downstream_roi=downstream_roi,
        )
        if start_worker:
            self._get_or_start_worker(safe_name, start_now=True)
        return self.get_junction_state(junction_id, start_workers=start_worker)

    def _evaluate_approach(
        self,
        junction_id: str,
        approach: str,
        cfg: ApproachConfig,
        *,
        start_workers: bool = True,
    ) -> Dict[str, Any]:
        if not cfg.video_filename or cfg.roi is None:
            return {
                "available": False,
                "video_filename": cfg.video_filename,
                "status": "UNAVAILABLE",
                "error": "No video or detection region configured",
                "total": None,
                "stopped": None,
                "moving": None,
                "classes": {vt: None for vt in SUPPORTED_VEHICLE_TYPES + UNSUPPORTED_VEHICLE_TYPES},
                "downstream_occupancy_pct": None,
                "loop_count": 0,
                "inference_ms": None,
            }

        worker = self._get_or_start_worker(cfg.video_filename, start_now=start_workers)
        if worker is None:
            return {
                "available": False,
                "video_filename": cfg.video_filename,
                "status": "ERROR",
                "error": f"Missing video file: {cfg.video_filename}",
                "total": None,
                "stopped": None,
                "moving": None,
                "classes": {vt: None for vt in SUPPORTED_VEHICLE_TYPES + UNSUPPORTED_VEHICLE_TYPES},
                "downstream_occupancy_pct": None,
                "loop_count": 0,
                "inference_ms": None,
            }

        snap = worker.snapshot()
        if snap["status"] in ("ERROR", "STALE"):
            return {
                "available": False,
                "video_filename": cfg.video_filename,
                "status": snap["status"],
                "error": snap["error"],
                "total": None,
                "stopped": None,
                "moving": None,
                "classes": {vt: None for vt in SUPPORTED_VEHICLE_TYPES + UNSUPPORTED_VEHICLE_TYPES},
                "downstream_occupancy_pct": None,
                "loop_count": snap["loop_count"],
                "inference_ms": snap["inference_ms"],
            }

        if snap["frame_index"] == 0:
            return {
                "available": False,
                "video_filename": cfg.video_filename,
                "status": snap["status"],
                "error": "Initializing video detection...",
                "total": None,
                "stopped": None,
                "moving": None,
                "classes": {vt: None for vt in SUPPORTED_VEHICLE_TYPES + UNSUPPORTED_VEHICLE_TYPES},
                "downstream_occupancy_pct": None,
                "loop_count": snap["loop_count"],
                "inference_ms": snap["inference_ms"],
            }

        detections: List[TrackedVehicle] = snap["detections"]
        in_roi = [
            d for d in detections if _box_center_in_roi(d.centroid_norm[0], d.centroid_norm[1], cfg.roi)
        ]

        # Unique track IDs prevent duplicate counting
        unique_by_id: Dict[int, TrackedVehicle] = {d.track_id: d for d in in_roi}
        vehicles = list(unique_by_id.values())

        classes: Dict[str, Optional[int]] = {vt: 0 for vt in SUPPORTED_VEHICLE_TYPES}
        classes["Auto-rickshaws"] = None  # Not supported by yolo11n.pt COCO weights

        stopped = 0
        for v in vehicles:
            if v.vehicle_class in classes and classes[v.vehicle_class] is not None:
                classes[v.vehicle_class] += 1
            if v.is_stopped:
                stopped += 1

        total = len(vehicles)
        moving = total - stopped

        downstream_pct: Optional[float] = None
        if cfg.downstream_roi is not None:
            ds_hits = [
                d
                for d in detections
                if _box_center_in_roi(d.centroid_norm[0], d.centroid_norm[1], cfg.downstream_roi)
            ]
            # Capacity-normalized occupancy heuristic within configured downstream box
            downstream_pct = round(min(100.0, (len(ds_hits) / 10.0) * 100.0), 1)

        self._obs_store.record_observation(
            junction_id=junction_id,
            approach_id=approach,
            video_filename=cfg.video_filename,
            loop_count=snap["loop_count"],
            total_vehicles=total,
            stopped_vehicles=stopped,
            moving_vehicles=moving,
            vehicle_classes=classes,
            downstream_occupancy_pct=downstream_pct,
        )

        return {
            "available": True,
            "video_filename": cfg.video_filename,
            "status": snap["status"],
            "error": None,
            "total": total,
            "stopped": stopped,
            "moving": moving,
            "classes": classes,
            "downstream_occupancy_pct": downstream_pct,
            "loop_count": snap["loop_count"],
            "inference_ms": snap["inference_ms"],
        }

    def get_junction_state(self, junction_id: str, *, start_workers: bool = True) -> Dict[str, Any]:
        meta = self._junctions[junction_id]
        app_map = self._assignments[junction_id]

        approaches_out: Dict[str, Any] = {}
        total_sum = 0
        stopped_sum = 0
        any_available = False
        downstream_values: List[float] = []

        for dir_name in APPROACHES:
            res = self._evaluate_approach(
                junction_id, dir_name, app_map[dir_name], start_workers=start_workers
            )
            approaches_out[dir_name] = res
            if res["available"] and isinstance(res["total"], int):
                any_available = True
                total_sum += res["total"]
                stopped_sum += res["stopped"] or 0
                if res["downstream_occupancy_pct"] is not None:
                    downstream_values.append(res["downstream_occupancy_pct"])

        # Predict queue clearance for the busiest active approach (or unavailable if none)
        best_app = None
        for dir_name in APPROACHES:
            ap = approaches_out[dir_name]
            if ap["available"] and isinstance(ap["stopped"], int):
                if best_app is None or ap["stopped"] > best_app["stopped"]:
                    best_app = ap

        if best_app is not None:
            qc_pred = queue_clearance_service.predict_from_camera_observation(
                camera_available=True,
                is_stale=False,
                stopped_vehicle_count=best_app["stopped"],
                total_vehicle_count=best_app["total"],
                classes=best_app["classes"],
                usable_lanes=meta.get("usable_lanes", 2),
                downstream_occupancy_pct=best_app["downstream_occupancy_pct"],
                data_source="RECORDED_DEMO_FOOTAGE",
            )
        else:
            qc_pred = queue_clearance_service.predict_from_camera_observation(
                camera_available=False,
                stopped_vehicle_count=None,
                total_vehicle_count=None,
                classes=None,
                usable_lanes=meta.get("usable_lanes", 2),
                data_source="RECORDED_DEMO_FOOTAGE",
            )

        return {
            "id": meta["id"],
            "name": meta["name"],
            "corridor": meta["corridor"],
            "usable_lanes": meta.get("usable_lanes", 2),
            "footage_source": "RECORDED_DEMO_FOOTAGE",
            "footage_label": "Recorded Demo Footage (Not Live CCTV)",
            "is_live_cctv": False,
            "model_name": "yolo11n.pt",
            "supported_classes": SUPPORTED_VEHICLE_TYPES,
            "unsupported_classes": UNSUPPORTED_VEHICLE_TYPES,
            "camera_connected": any_available,
            "detected_vehicle_count": total_sum if any_available else None,
            "estimated_queue": stopped_sum if any_available else None,
            "downstream_occupancy_pct": (
                round(sum(downstream_values) / len(downstream_values), 1)
                if downstream_values
                else None
            ),
            "predicted_queue_clearance_sec": qc_pred["predicted_sec"],
            "queue_clearance_prediction": qc_pred,
            "approaches": approaches_out,
        }

    def get_all_junctions(self, *, start_workers: bool = True) -> List[Dict[str, Any]]:
        return [
            self.get_junction_state(jid, start_workers=start_workers)
            for jid in self._junctions
        ]

    def get_annotated_frame(self, junction_id: str, approach: str) -> Optional[bytes]:
        if junction_id not in self._assignments or approach not in APPROACHES:
            return None
        cfg = self._assignments[junction_id][approach]
        if not cfg.video_filename or cfg.roi is None:
            return None
        worker = self._get_or_start_worker(cfg.video_filename, start_now=True)
        if worker is None:
            return None
        snap = worker.snapshot()
        return snap.get("jpeg")

    def active_worker_count(self) -> int:
        with self._lock:
            return sum(1 for w in self._workers.values() if w._thread and w._thread.is_alive())

    def get_health_summary(self) -> Dict[str, Any]:
        """Lightweight camera status summary for /health without starting workers or inference."""
        videos = self.discover_videos()
        with self._lock:
            workers = list(self._workers.values())
            statuses = [w._status for w in workers]
            alive_count = sum(1 for w in workers if w._thread and w._thread.is_alive())

        total_w = len(workers)
        if not videos and total_w == 0:
            cam_status = "no_footage_configured"
        elif total_w == 0:
            cam_status = "idle"
        elif all(s == "ERROR" for s in statuses):
            cam_status = "unavailable"
        elif any(s == "ERROR" for s in statuses):
            cam_status = "degraded"
        elif any(s == "RUNNING" for s in statuses):
            cam_status = "active"
        elif any(s == "STARTING" for s in statuses):
            cam_status = "starting"
        else:
            cam_status = "idle"

        return {
            "status": cam_status,
            "discovered_videos": len(videos),
            "active_workers": alive_count,
            "total_workers": total_w,
        }

    def shutdown(self) -> None:
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
        for w in workers:
            w.stop()

    def reset_for_tests(self, video_dir: Optional[Path] = None) -> None:
        self.shutdown()
        if video_dir is not None:
            self._video_dir = video_dir
        self._discovered_cache.clear()
        self._init_defaults()


camera_vision_service = CameraVisionService()
