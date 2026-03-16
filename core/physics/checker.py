"""
core/physics/checker.py
Frame-by-frame anomaly detection.
Compares observed motion in the video against the force baselines from ForceMapper.
"""

import logging
logger = logging.getLogger(__name__)


class AnomalyChecker:
    """
    Checks a video against a set of force baselines and returns any violations.

    Each check is an isolated method — easy to add new checks independently,
    and each can be unit tested with synthetic frame data.
    """

    def check(self, video_path: str, forces: list[dict]) -> list[dict]:
        """
        Runs all applicable checks and returns a list of anomalies.
        Returns an empty list if the video is physically plausible.

        Args:
            video_path: path to the video file
            forces:     output from ForceMapper.build()

        Returns:
            List of anomaly dicts:
            [
              {
                "force":       "inertia_momentum",
                "severity":    "high",        # high | medium | low
                "timestamp":   "0:04-0:07",
                "description": "Car stops in 0.06s — requires 56g deceleration",
                "expected":    "min stop distance 90m at 120 km/h",
                "observed":    "stop distance ~0m",
              }
            ]
        """
        anomalies = []
        force_map = {f["name"]: f for f in forces}

        # TODO: wire in real OpenCV frame extraction and object tracking
        # frames = self._extract_frames(video_path)
        # tracks = self._track_objects(frames)
        #
        # Then pass tracks to each check:
        # anomalies += self._check_deceleration(tracks, force_map)
        # anomalies += self._check_shadow_angles(frames, force_map)
        # anomalies += self._check_fluid_flow(frames, force_map)
        # anomalies += self._check_trajectories(tracks, force_map)

        logger.info(f"Checked video against {len(forces)} forces — {len(anomalies)} anomalies found")
        return anomalies

    # ── Individual checks (implement one at a time) ───────────────────────────

    def _check_deceleration(self, tracks: list, force_map: dict) -> list[dict]:
        """
        Detects physically impossible acceleration or deceleration.
        Compares frame-to-frame velocity changes against inertia baselines.
        """
        anomalies = []
        # TODO: for each tracked object, compute velocity between frames
        # If deceleration > physically possible given mass, add anomaly
        return anomalies

    def _check_shadow_angles(self, frames: list, force_map: dict) -> list[dict]:
        """
        Detects inconsistent shadow directions in the same frame.
        All shadows must point within ±5° of each other.
        """
        anomalies = []
        # TODO: detect shadow edges with Canny, compute angles, compare
        return anomalies

    def _check_fluid_flow(self, frames: list, force_map: dict) -> list[dict]:
        """
        Detects liquid flowing upward without a visible pressure source.
        """
        anomalies = []
        # TODO: detect liquid regions with color segmentation,
        # compute optical flow direction, flag upward motion
        return anomalies

    def _check_trajectories(self, tracks: list, force_map: dict) -> list[dict]:
        """
        Detects projectile trajectories that don't follow parabolic arcs.
        """
        anomalies = []
        # TODO: fit a parabola to each tracked arc,
        # flag if residuals are too large or angle is out of range
        return anomalies

    def _extract_frames(self, video_path: str) -> list:
        """Extract frames from video using OpenCV."""
        # import cv2
        # cap = cv2.VideoCapture(video_path)
        # frames = []
        # while cap.isOpened():
        #     ret, frame = cap.read()
        #     if not ret: break
        #     frames.append(frame)
        # cap.release()
        # return frames
        return []

    def _track_objects(self, frames: list) -> list:
        """Track object positions across frames using YOLOv8 + ByteTrack."""
        # from ultralytics import YOLO
        # model = YOLO("yolov8n.pt")
        # results = model.track(frames, persist=True)
        # return results
        return []
