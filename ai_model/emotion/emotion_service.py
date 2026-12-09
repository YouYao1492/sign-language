import cv2
import mediapipe as mp
import numpy as np
import statistics
from threading import Lock

from emotion.emotion_detector import EmotionDetector

emotion_detector = EmotionDetector()

mp_face_mesh = mp.solutions.face_mesh

_FEATURE_NAMES = (
    "eye",
    "mouth",
    "eyebrow",
    "smile",
    "smile_curve",
)
_BASELINE_SAMPLE_COUNT = 20
_MAX_TRACKED_SESSIONS = 64


def _measure_features(landmarks):
    # 嘴角位置
    left_mouth = landmarks[61]
    right_mouth = landmarks[291]

    # 嘴巴中央
    mouth_center = landmarks[13]

    # 嘴角寬度
    smile_width = abs(
        right_mouth.x - left_mouth.x
    )

    # 嘴角相對高度
    smile_curve = (
        mouth_center.y
        - (left_mouth.y + right_mouth.y) / 2
    )

    # 左眼上下距離
    left_eye_open = abs(
        landmarks[159].y
        - landmarks[145].y
    )

    # 右眼上下距離
    right_eye_open = abs(
        landmarks[386].y
        - landmarks[374].y
    )

    # 雙眼平均
    eye_open = (left_eye_open + right_eye_open) / 2

    return {
        "smile": smile_width,
        "smile_curve": smile_curve,
        "mouth": abs(landmarks[14].y - landmarks[13].y),
        "eye": eye_open,
        "eyebrow": abs(landmarks[70].y - landmarks[159].y),
    }


def _rank_emotions(emotions):
    top_emotions = sorted(
        emotions.items(),
        key=lambda item: item[1],
        reverse=True,
    )[:2]
    top1, top2 = top_emotions
    total = top1[1] + top2[1]

    if total <= 0:
        score1 = score2 = 0
    else:
        score1 = round(top1[1] / total * 100)
        score2 = 100 - score1

    return {
        "emotion1": top1[0],
        "score1": score1,
        "emotion2": top2[0],
        "score2": score2,
    }


class EmotionFrameAnalyzer:
    def __init__(self):
        self._lock = Lock()
        self._face_mesh = None
        self._sessions = {}

    def analyze(self, image_bytes, session_id):
        frame = cv2.imdecode(
            np.frombuffer(image_bytes, dtype=np.uint8),
            cv2.IMREAD_COLOR,
        )
        if frame is None:
            raise ValueError("影格不是有效的圖片。")

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        with self._lock:
            if self._face_mesh is None:
                self._face_mesh = mp_face_mesh.FaceMesh(
                    static_image_mode=True,
                    max_num_faces=1,
                    refine_landmarks=True,
                    min_detection_confidence=0.5,
                )

            state = self._sessions.get(session_id)
            if state is None:
                if len(self._sessions) >= _MAX_TRACKED_SESSIONS:
                    self._sessions.pop(next(iter(self._sessions)))
                state = {"samples": [], "baseline": None}
                self._sessions[session_id] = state

            face_results = self._face_mesh.process(rgb)
            if not face_results.multi_face_landmarks:
                return {
                    "ready": False,
                    "samples": len(state["samples"]),
                    "required_samples": _BASELINE_SAMPLE_COUNT,
                }

            features = _measure_features(
                face_results.multi_face_landmarks[0].landmark
            )
            

            if state["baseline"] is None:
                state["samples"].append(features)
                sample_count = len(state["samples"])
                if sample_count < _BASELINE_SAMPLE_COUNT:
                    return {
                        "ready": False,
                        "samples": sample_count,
                        "required_samples": _BASELINE_SAMPLE_COUNT,
                    }

                state["baseline"] = {
                    name: sum(sample[name] for sample in state["samples"])
                    / sample_count
                    for name in _FEATURE_NAMES
                }
                state["samples"].clear()
                return {
                    "ready": False,
                    "samples": _BASELINE_SAMPLE_COUNT,
                    "required_samples": _BASELINE_SAMPLE_COUNT,
                }

            baseline = state["baseline"]
            emotions = emotion_detector.predict(
            mouth_change=features["mouth"] - baseline["mouth"],
            eye_change=features["eye"] - baseline["eye"],
            eyebrow_change=features["eyebrow"] - baseline["eyebrow"],
            smile_change=features["smile"] - baseline["smile"],
            smile_curve_change=(
                features["smile_curve"]
                - baseline["smile_curve"]
              ),
            )
            result = _rank_emotions(emotions)
            result["ready"] = True
            return result

    def close(self):
        with self._lock:
            if self._face_mesh is not None:
                self._face_mesh.close()
                self._face_mesh = None


emotion_frame_analyzer = EmotionFrameAnalyzer()


def detect_video_emotion(video_path):

    face_mesh = mp_face_mesh.FaceMesh(
        static_image_mode=False,
        max_num_faces=1,
        refine_landmarks=True,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5,
    )

    capture = cv2.VideoCapture(video_path)

    eye_samples = []
    mouth_samples = []
    eyebrow_samples = []
    smile_samples = []
    smile_curve_samples = []
    baseline = None
    latest_emotions = None

    try:

        while capture.isOpened():

            success, frame = capture.read()

            if not success:
                break

            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

            face_results = face_mesh.process(rgb)

            if not face_results.multi_face_landmarks:
                continue

            landmarks = (
                face_results
                .multi_face_landmarks[0]
                .landmark
            )
            features = _measure_features(landmarks)

            # ----------------
            # Baseline 建立
            # ----------------

            if baseline is None:
                eye_samples.append(features["eye"])
                mouth_samples.append(features["mouth"])
                eyebrow_samples.append(features["eyebrow"])
                smile_samples.append(features["smile"])
                smile_curve_samples.append(features["smile_curve"])

                if len(eye_samples) < _BASELINE_SAMPLE_COUNT:
                    continue

                baseline = (
                    statistics.median(eye_samples),
                    statistics.median(mouth_samples),
                    statistics.median(eyebrow_samples),
                    statistics.median(smile_samples),
                    statistics.median(smile_curve_samples),
                )

                print("BASELINE READY")

                continue

            (
                baseline_eye,
                baseline_mouth,
                baseline_eyebrow,
                baseline_smile,
                baseline_smile_curve,
            ) = baseline

            emotions = (
                emotion_detector.predict(
                    features["mouth"] - baseline_mouth,
                    features["eye"] - baseline_eye,
                    features["eyebrow"] - baseline_eyebrow,
                    features["smile"] - baseline_smile,
                    features["smile_curve"] - baseline_smile_curve,
                )
            )

            print(
                "CHANGE:",
                round(features["mouth"] - baseline_mouth, 4),
                round(features["eye"] - baseline_eye, 4),
                round(features["eyebrow"] - baseline_eyebrow, 4),
            )

            latest_emotions = sorted(
                emotions.items(),
                key=lambda item: item[1],
                reverse=True,
            )

    finally:

        capture.release()
        face_mesh.close()

    if latest_emotions is None:
        return None

    return _rank_emotions(dict(latest_emotions))