import math
import statistics
import time
from math import isfinite
from threading import Lock

import cv2
import mediapipe as mp
import numpy as np

from emotion.emotion_detector import EmotionDetector

emotion_detector = EmotionDetector()

mp_face_mesh = mp.solutions.face_mesh

_FEATURE_NAMES = (
    "eye",
    "mouth",
    "eyebrow",
    "smile",
    "smile_curve",
    "left_corner_curve",
    "right_corner_curve",
    "brow_asymmetry",
    "head_tilt",
    "inner_brow",
    "eye_squint",
    )
AUTO_BASELINE_SAMPLES = 8
# 需依實際特徵尺度調整此門檻。
BASELINE_STABILITY_THRESHOLD = 0.003
_PERSONAL_CALIBRATION_SAMPLE_COUNT = 20
_MAX_TRACKED_SESSIONS = 64
_LATEST_EMOTION_MAX_AGE_SECONDS = 10
_CALIBRATION_STAGES = (
    ("NEUTRAL", "保持自然表情"),
    ("SMILE", "露出微笑"),
    ("MOUTH_DOWN", "讓嘴角自然下垂"),
)
_PERSONAL_STRENGTH_EPSILON = 1e-6


def _features_are_valid(features):
    return all(
        name in features and isfinite(float(features[name]))
        for name in _FEATURE_NAMES
    )


def _median_features(samples):
    return {
        name: statistics.median(sample[name] for sample in samples)
        for name in _FEATURE_NAMES
    }


def _baseline_is_stable(samples):
    if len(samples) < AUTO_BASELINE_SAMPLES:
        return False

    for name in _FEATURE_NAMES:
        values = [
            sample[name]
            for sample in samples
        ]
        variation = max(values) - min(values)

        if variation > BASELINE_STABILITY_THRESHOLD:
            return False

    return True


def _personal_calibration_progress(state, status="collecting"):
    stage_index = state["stage_index"]
    stage = (
        _CALIBRATION_STAGES[stage_index]
        if stage_index < len(_CALIBRATION_STAGES)
        else None
    )
    return {
        "ready": False,
        "mode": "PERSONAL_CALIBRATION",
        "baseline_mode": "AUTO_BASELINE",
        "baseline_ready": True,
        "calibration_status": status,
        "calibration_complete": False,
        "profile_order_validated": False,
        "stage": stage[0] if stage else None,
        "stage_prompt": stage[1] if stage else None,
        "stage_index": min(stage_index + 1, len(_CALIBRATION_STAGES)),
        "stage_count": len(_CALIBRATION_STAGES),
        "samples": len(state["samples"]),
        "required_samples": _PERSONAL_CALIBRATION_SAMPLE_COUNT,
    }


def _baseline_progress(state):
    baseline_ready = state["baseline"] is not None
    sample_count = len(state["baseline_samples"])
    return {
        "ready": False,
        "mode": state["mode"],
        "baseline_mode": "AUTO_BASELINE",
        "baseline_ready": baseline_ready,
        "baseline_stable": state["baseline_stable"],
        "calibration_status": (
            "auto_baseline"
            if baseline_ready and state["baseline_stable"]
            else "auto_baseline_provisional"
            if baseline_ready
            else "collecting_baseline"
        ),
        "calibration_complete": False,
        "profile_order_validated": False,
        "samples": (
            sample_count
            if not baseline_ready
            else AUTO_BASELINE_SAMPLES
        ),
        "required_samples": AUTO_BASELINE_SAMPLES,
    }


def _measure_features(landmarks):
    # 嘴角
    left_corner = landmarks[61]
    right_corner = landmarks[291]

    # 嘴巴中心上下點
    upper_lip = landmarks[13]
    lower_lip = landmarks[14]

    # 嘴巴中心高度
    mouth_center_y = (
        upper_lip.y + lower_lip.y
    ) / 2

    # 嘴角相對中心高度
    left_corner_curve = mouth_center_y - left_corner.y
    right_corner_curve = mouth_center_y - right_corner.y

    # 左右嘴角平均
    smile_curve = (
        left_corner_curve + right_corner_curve
    ) / 2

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

    # ============================
    # Eye Squint
    # ============================
    # 左眼寬度
    left_eye_width = abs(
        landmarks[33].x - landmarks[133].x
    )

    # 右眼寬度
    right_eye_width = abs(
        landmarks[263].x - landmarks[362].x
    )

    # 左右眼睛開合比例
    left_eye_ratio = (
        left_eye_open / max(left_eye_width, 1e-6)
    )
    right_eye_ratio = (
        right_eye_open / max(right_eye_width, 1e-6)
    )

    eye_squint = (
        left_eye_ratio + right_eye_ratio
    ) / 2

    # 眉毛內側距離
    inner_brow_distance = abs(
        landmarks[336].x - landmarks[107].x
    )

    # 雙眼外側距離，作為臉部比例參考
    face_width = abs(
        landmarks[263].x - landmarks[33].x
    )
    face_width = max(face_width, 1e-6)

    # 正規化眉毛距離
    inner_brow_ratio = inner_brow_distance / face_width

    eyebrow_ratio = abs(
        landmarks[70].y - landmarks[159].y
    )
    # 左右眉毛高度
    left_brow_y = landmarks[70].y
    right_brow_y = landmarks[300].y

    # 左右眼睛上緣
    left_eye_y = landmarks[159].y
    right_eye_y = landmarks[386].y

    # 眉毛相對眼睛高度
    left_brow_height = left_eye_y - left_brow_y
    right_brow_height = right_eye_y - right_brow_y

    # 眉毛不對稱程度
    brow_asymmetry = abs(
        left_brow_height - right_brow_height
    )
    # 使用雙眼外側位置估計畫面中的頭部傾斜
    left_eye_outer = landmarks[33]
    right_eye_outer = landmarks[263]

    dx = right_eye_outer.x - left_eye_outer.x
    dy = right_eye_outer.y - left_eye_outer.y

    head_tilt = math.degrees(
        math.atan2(dy, dx)
    )

    return {
        "smile": abs(
            right_corner.x - left_corner.x
        ),
        "smile_curve": smile_curve,
        "left_corner_curve": left_corner_curve,
        "right_corner_curve": right_corner_curve,
        "mouth": abs(
            lower_lip.y - upper_lip.y
        ),
        "mouth_open": abs(
            lower_lip.y - upper_lip.y
        ),
        "eye": eye_open,
        "eye_squint": eye_squint,
        "eyebrow": eyebrow_ratio,
        "inner_brow": inner_brow_ratio,
        "brow_asymmetry": brow_asymmetry,
        "head_tilt": head_tilt,
    }


def _rank_emotions(emotions):
    scores = {
        name: max(0.0, float(score))
        for name, score in emotions.items()
    }

    ranked = sorted(
        scores.items(),
        key=lambda item: item[1],
        reverse=True
    )

    top1, top2 = ranked[:2]

    total = sum(scores.values())

    if total <= 0:
        return {
            "emotion1": "UNCERTAIN",
            "score1": 0,
            "emotion2": "UNCERTAIN",
            "score2": 0,
        }

    score1 = round(top1[1] / total * 100)
    score2 = round(top2[1] / total * 100)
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
                state = {
                    "mode": "AUTO",
                    "stage_index": 0,
                    "samples": [],
                    "baseline": None,
                    "baseline_stable": False,
                    "baseline_samples": [],
                    "profiles": {},
                    "personal_calibration_status": "not_started",
                    "personal_calibration_error": None,
                    "latest_result": None,
                    "latest_result_at": None,
                }
                self._sessions[session_id] = state

            face_results = self._face_mesh.process(rgb)
            if not face_results.multi_face_landmarks:
                if state["baseline"] is None:
                    return _baseline_progress(state)
                if state["mode"] == "PERSONAL_CALIBRATION":
                    return _personal_calibration_progress(state)
                return {
                    "ready": False,
                    "mode": state["mode"],
                    "baseline_mode": (
                        "AUTO_BASELINE"
                        if state["mode"] == "AUTO"
                        else state["mode"]
                    ),
                    "baseline_ready": True,
                }

            features = _measure_features(
                face_results.multi_face_landmarks[0].landmark
            )
            if not _features_are_valid(features):
                if state["baseline"] is None:
                    return _baseline_progress(state)
                if state["mode"] == "PERSONAL_CALIBRATION":
                    return _personal_calibration_progress(state)
                return {
                    "ready": False,
                    "mode": state["mode"],
                    "baseline_mode": (
                        "AUTO_BASELINE"
                        if state["mode"] == "AUTO"
                        else state["mode"]
                    ),
                    "baseline_ready": True,
                }

            if state["baseline"] is None:
                if features["mouth"] > 0.025 or features["eye"] < 0.005:
                    return _baseline_progress(state)

                samples = state["baseline_samples"]
                samples.append(features.copy())

                if len(samples) > AUTO_BASELINE_SAMPLES:
                    del samples[:-AUTO_BASELINE_SAMPLES]

                if len(samples) < AUTO_BASELINE_SAMPLES:
                    return _baseline_progress(state)

                state["baseline"] = _median_features(samples)
                state["baseline_stable"] = _baseline_is_stable(samples)
                return _baseline_progress(state)

            calibration_error = None
            if state["mode"] == "PERSONAL_CALIBRATION":
                stage_index = state["stage_index"]
                stage_name = _CALIBRATION_STAGES[stage_index][0]
                state["samples"].append(features)
                if (
                    len(state["samples"])
                    >= _PERSONAL_CALIBRATION_SAMPLE_COUNT
                ):
                    sample_count = len(state["samples"])
                    state["profiles"][stage_name] = {
                        name: sum(
                            sample[name] for sample in state["samples"]
                        ) / sample_count
                        for name in _FEATURE_NAMES
                    }
                    state["samples"].clear()
                    state["stage_index"] += 1

                    if state["stage_index"] == len(_CALIBRATION_STAGES):
                        neutral_curve = state["profiles"]["NEUTRAL"]["smile_curve"]
                        smile_curve = state["profiles"]["SMILE"]["smile_curve"]
                        down_curve = state["profiles"]["MOUTH_DOWN"]["smile_curve"]
                        smile_range = smile_curve - neutral_curve
                        down_range = neutral_curve - down_curve

                        MIN_PROFILE_RANGE = 0.002

                        profile_valid = (
                            smile_range >= MIN_PROFILE_RANGE
                            and down_range >= MIN_PROFILE_RANGE
                        )

                        if not profile_valid:
                            state["profiles"].clear()
                            state["stage_index"] = 0
                            state["mode"] = "AUTO"
                            state["personal_calibration_status"] = "invalid"
                            state["personal_calibration_error"] = (
                                "校正範圍不足或順序不符（需滿足 "
                                "smile_curve > neutral_curve > down_curve，"
                                "且個人範圍至少為 0.002），已清空個人化資料。"
                            )
                            calibration_error = state["personal_calibration_error"]
                        else:
                            state["mode"] = "PERSONALIZED"
                            state["personal_calibration_status"] = "complete"
                            state["personal_calibration_error"] = None
                else:
                    state["personal_calibration_status"] = "collecting"

            if state["mode"] == "PERSONALIZED":
                neutral = state["profiles"]["NEUTRAL"]
                smile = state["profiles"]["SMILE"]
                mouth_down = state["profiles"]["MOUTH_DOWN"]
                current_curve = features["smile_curve"]
                neutral_curve = neutral["smile_curve"]
                personal_smile_range = smile["smile_curve"] - neutral_curve
                personal_down_range = neutral_curve - mouth_down["smile_curve"]
                emotions = emotion_detector.predict(
                    mouth_change=features["mouth"] - neutral["mouth"],
                    eye_change=features["eye"] - neutral["eye"],
                    eyebrow_change=features["eyebrow"] - neutral["eyebrow"],
                    left_corner_change=(
                        features["left_corner_curve"]
                        - neutral["left_corner_curve"]
                    ),
                    right_corner_change=(
                        features["right_corner_curve"]
                        - neutral["right_corner_curve"]
                    ),
                    brow_asymmetry_change=(
                        features["brow_asymmetry"]
                        - neutral["brow_asymmetry"]
                    ),
                    head_tilt_change=(
                        features["head_tilt"] - neutral["head_tilt"]
                    ),
                    inner_brow_change=(
                        features["inner_brow"] - neutral["inner_brow"]
                    ),
                    eye_squint_change=(
                        features["eye_squint"] - neutral["eye_squint"]
                    ),
                    smile_change=features["smile"] - neutral["smile"],
                    smile_curve_change=current_curve - neutral_curve,
                    smile_strength=max(
                        0.0,
                        (current_curve - neutral_curve)
                        / max(personal_smile_range, _PERSONAL_STRENGTH_EPSILON),
                    ),
                    down_strength=max(
                        0.0,
                        (neutral_curve - current_curve)
                        / max(personal_down_range, _PERSONAL_STRENGTH_EPSILON),
                    ),
                )
                print(
                    "PERSONALIZED TENSE |",
                    "INNER_BROW:",
                    round(
                        features["inner_brow"]
                        - neutral["inner_brow"],
                        5
                    ),
                    "EYE_SQUINT:",
                    round(
                        features["eye_squint"]
                        - neutral["eye_squint"],
                        5
                    ),
                    "TENSE:",
                    round(emotions["TENSE"], 2),
                )
            else:
                baseline = state["baseline"]
                changes = {
                    "mouth_change": features["mouth"] - baseline["mouth"],
                    "eye_change": features["eye"] - baseline["eye"],
                    "eyebrow_change": (
                        features["eyebrow"] - baseline["eyebrow"]
                    ),
                    "left_corner_change": (
                        features["left_corner_curve"]
                        - baseline["left_corner_curve"]
                    ),
                    "right_corner_change": (
                        features["right_corner_curve"]
                        - baseline["right_corner_curve"]
                    ),
                    "brow_asymmetry_change": (
                        features["brow_asymmetry"]
                        - baseline["brow_asymmetry"]
                    ),
                    "head_tilt_change": (
                        features["head_tilt"] - baseline["head_tilt"]
                    ),
                    "inner_brow_change": (
                        features["inner_brow"] - baseline["inner_brow"]
                    ),
                    "eye_squint_change": (
                        features["eye_squint"] - baseline["eye_squint"]
                    ),
                    "smile_change": features["smile"] - baseline["smile"],
                    "smile_curve_change": (
                        features["smile_curve"] - baseline["smile_curve"]
                    ),
                }
                emotions = emotion_detector.predict(**changes)
                print(
                    "SAD DEBUG |",
                    "LEFT:",
                    round(changes["left_corner_change"], 5),
                    "RIGHT:",
                    round(changes["right_corner_change"], 5),
                    "CURVE:",
                    round(changes["smile_curve_change"], 5),
                    "SAD:",
                    round(emotions["SAD"], 2),
                    "CALM:",
                    round(emotions["CALM"], 2),
                )
                print(
                    "SAD DEBUG |",
                    "LEFT:",
                    round(changes["left_corner_change"], 5),
                    "RIGHT:",
                    round(changes["right_corner_change"], 5),
                    "CURVE:",
                    round(changes["smile_curve_change"], 5),
                    "SAD:",
                    round(emotions["SAD"], 2),
                    "CALM:",
                    round(emotions["CALM"], 2),
                )
                print(
                    "TENSE DEBUG |",
                    "INNER_BROW:",
                    round(changes["inner_brow_change"], 5),
                    "EYE_SQUINT:",
                    round(changes["eye_squint_change"], 5),
                    "TENSE:",
                    round(emotions["TENSE"], 2),
                )
                print(
                    "MOUTH_CHANGE:",
                    round(
                        features["mouth"] - baseline["mouth"],
                        5
                    ),
                    "EYE_CHANGE:",
                    round(
                        features["eye"] - baseline["eye"],
                        5
                    ),
                )
                # if (
                #     state["mode"] == "AUTO"
                #     and emotions["CALM"] >= 60.0
                # ):
                #     state["baseline_samples"].append(features)
                #     del state["baseline_samples"][:-AUTO_BASELINE_SAMPLES]
                #     state["baseline"] = _median_features(
                #         state["baseline_samples"]
                #     )

            print(
                "MODE:",
                state["mode"],
                "CURVE:",
                round(features["smile_curve"], 5),
                "SAD:",
                round(emotions["SAD"], 2),
                "CALM:",
                round(emotions["CALM"], 2),
                "HAPPY:",
                round(emotions["HAPPY"], 2),
                "SURPRISE:",
                round(emotions["SURPRISE"], 2),
                "TENSE:",
                round(emotions["TENSE"], 2),
            )

            result = _rank_emotions(emotions)
            result["ready"] = True
            result["mode"] = state["mode"]
            result["baseline_mode"] = (
                "AUTO_BASELINE"
                if state["mode"] in ("AUTO", "PERSONAL_CALIBRATION")
                else state["mode"]
            )
            result["baseline_ready"] = True
            if state["mode"] == "PERSONAL_CALIBRATION":
                result.update(
                    _personal_calibration_progress(state)
                )
                result["ready"] = False
            elif state["personal_calibration_status"] == "invalid":
                result["calibration_status"] = "invalid"
                result["calibration_complete"] = False
                result["profile_order_validated"] = False
                result["calibration_error"] = (
                    calibration_error
                    or state["personal_calibration_error"]
                )
            elif state["mode"] == "PERSONALIZED":
                result["calibration_status"] = "complete"
                result["calibration_complete"] = True
                result["profile_order_validated"] = True
            else:
                result["calibration_status"] = (
                    "auto_baseline"
                    if state["baseline_stable"]
                    else "auto_baseline_provisional"
                )
            if result["ready"]:
                state["latest_result"] = result.copy()
                state["latest_result_at"] = time.monotonic()
            else:
                state["latest_result"] = None
                state["latest_result_at"] = None
            return result

    def latest_emotion(self, session_id):
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None:
                return None

            result = state["latest_result"]
            result_at = state["latest_result_at"]
            if (
                result is None
                or result_at is None
                or time.monotonic() - result_at > _LATEST_EMOTION_MAX_AGE_SECONDS
            ):
                return None

            return {
                name: result[name]
                for name in ("emotion1", "score1", "emotion2", "score2")
            }

    def start_personal_calibration(self, session_id):
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None or state["baseline"] is None:
                raise ValueError("自動基準尚未建立，暫時無法開始個人化校正。")

            state["mode"] = "PERSONAL_CALIBRATION"
            state["latest_result"] = None
            state["latest_result_at"] = None
            state["stage_index"] = 0
            state["samples"].clear()
            state["profiles"].clear()
            state["personal_calibration_status"] = "collecting"
            state["personal_calibration_error"] = None
            return _personal_calibration_progress(state)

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

    baseline_samples = []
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

            if baseline is None:
                if not _features_are_valid(features):
                    continue
                baseline_samples.append(features)
                if len(baseline_samples) < AUTO_BASELINE_SAMPLES:
                    continue
                baseline = _median_features(baseline_samples)
                print("BASELINE READY")
                continue

            changes = {
                "mouth_change": (
                    features["mouth"] - baseline["mouth"]
                ),
                "eye_change": (
                    features["eye"] - baseline["eye"]
                ),
                "eyebrow_change": (
                    features["eyebrow"] - baseline["eyebrow"]
                ),
                "smile_change": (
                    features["smile"] - baseline["smile"]
                ),
                "smile_curve_change": (
                    features["smile_curve"] - baseline["smile_curve"]
                ),
                "left_corner_change": (
                    features["left_corner_curve"]
                    - baseline["left_corner_curve"]
                ),
                "right_corner_change": (
                    features["right_corner_curve"]
                    - baseline["right_corner_curve"]
                ),
                "brow_asymmetry_change": (
                    features["brow_asymmetry"]
                    - baseline["brow_asymmetry"]
                ),
                "head_tilt_change": (
                    features["head_tilt"] - baseline["head_tilt"]
                ),
                "inner_brow_change": (
                    features["inner_brow"]
                    - baseline["inner_brow"]
                ),

                "eye_squint_change": (
                    features["eye_squint"]
                    - baseline["eye_squint"]
                ),
            }
            emotions = emotion_detector.predict(**changes)
            print(
                "SAD DEBUG |",
                "LEFT:",
                round(changes["left_corner_change"], 5),
                "RIGHT:",
                round(changes["right_corner_change"], 5),
                "CURVE:",
                round(changes["smile_curve_change"], 5),
                "SAD:",
                round(emotions["SAD"], 2),
                "CALM:",
                round(emotions["CALM"], 2),
            )
            print(
                "SURPRISE DEBUG |",
                "MOUTH:",
                round(changes["mouth_change"], 5),
                "EYE:",
                round(changes["eye_change"], 5),
                "SURPRISE:",
                round(emotions["SURPRISE"], 2),
            )
            print(
                "TENSE DEBUG |",
                "INNER_BROW:",
                round(changes["inner_brow_change"], 5),
                "EYE_SQUINT:",
                round(changes["eye_squint_change"], 5),
                "TENSE:",
                round(emotions["TENSE"], 2),
            )
            print(
                "SURPRISE:",
                round(emotions["SURPRISE"], 2),
                "SAD:",
                round(emotions["SAD"], 2),
                "HAPPY:",
                round(emotions["HAPPY"], 2),
                "CALM:",
                round(emotions["CALM"], 2),
                "TENSE:",
                round(emotions["TENSE"], 2),
            )
            if emotions["CALM"] >= 60.0:
                baseline_samples.append(features)
                del baseline_samples[:-AUTO_BASELINE_SAMPLES]
                baseline = _median_features(baseline_samples)

            print(
                "CHANGE:",
                round(changes["mouth_change"], 4),
                round(changes["eye_change"], 4),
                round(changes["eyebrow_change"], 4),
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