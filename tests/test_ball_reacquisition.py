from types import SimpleNamespace

import cv2
import numpy as np

from sports_vision.config import PipelineConfig
from sports_vision.homography import PitchCalibration
from sports_vision import pipeline


class _Tensor:
    # Minimal CPU tensor interface for deterministic detector output (no model download).
    def __init__(self, values):
        self.values = np.asarray(values)

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.values


class _BallBoxes:
    def __init__(self, x):
        self.xyxy = _Tensor([[x - 2, 32, x + 2, 36]])
        self.cls = _Tensor([32])
        self.conf = _Tensor([0.9])
        self.id = None

    def __len__(self):
        return 1


class _Detector:
    def __init__(self, positions):
        self.positions = iter(positions)

    def track(self, frame, **kwargs):
        x = next(self.positions)
        return [SimpleNamespace(boxes=None if x is None else _BallBoxes(x))]


def test_ball_reappears_after_tracking_gap(tmp_path, monkeypatch):
    # Identity metric calibration; a 50 m jump after 0.1 s is rejected,
    # but after over a second without an accepted ball, reacquisition is needed.
    points = np.array([[0, 0], [105, 0], [105, 68], [0, 68]], dtype=np.float32)
    calibration = PitchCalibration(points, points)
    positions = [10, 60] + [None] * 10 + [60, 61, 10]
    source = tmp_path / "synthetic.mp4"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 100))
    assert writer.isOpened()
    for _ in positions:
        writer.write(np.zeros((100, 160, 3), dtype=np.uint8))
    writer.release()

    detector = _Detector(positions)
    monkeypatch.setattr(pipeline.SportsVisionPipeline, "_load_models", lambda self: (detector, None))
    original_annotate = pipeline.annotate_frame
    rendered_balls = []

    def record_annotation(frame, players, ball):
        rendered_balls.append(ball["field_position"] if ball is not None else None)
        return original_annotate(frame, players, ball)

    monkeypatch.setattr(pipeline, "annotate_frame", record_annotation)
    summary = pipeline.SportsVisionPipeline(calibration, PipelineConfig(draw_minimap=False)).run(source, tmp_path / "out")
    assert summary["frames_processed"] == len(positions)
    assert rendered_balls[0] == (10, 34)
    assert rendered_balls[1:12] == [None] * 11
    assert rendered_balls[12:] == [(60, 34), (61, 34), None]
