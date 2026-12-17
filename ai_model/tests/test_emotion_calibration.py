import math
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

AI_MODEL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_MODEL_ROOT))

from emotion import emotion_service
from emotion.emotion_detector import EmotionDetector


class FakeFaceMesh:
    def process(self, image):
        face = SimpleNamespace(landmark=[])
        return SimpleNamespace(multi_face_landmarks=[face])

    def close(self):
        pass


def _features(curve, smile=0.05, mouth=0.02, eye=0.02):
    return {
        "eye": eye,
        "mouth": mouth,
        "mouth_open": mouth,
        "eyebrow": 0.02,
        "smile": smile,
        "smile_curve": curve,
        "left_corner_curve": curve,
        "right_corner_curve": curve,
        "brow_asymmetry": 0.0,
        "head_tilt": 0.0,
        "inner_brow": 0.0,
        "eye_squint": 0.0,
    }


class EmotionCalibrationTests(unittest.TestCase):
    def test_rank_emotions_returns_uncertain_when_total_is_zero(self):
        ranked = emotion_service._rank_emotions({
            "CALM": 0.0,
            "HAPPY": -1.0,
            "SURPRISE": 0.0,
            "SAD": -2.0,
            "TENSE": 0.0,
        })

        self.assertEqual(
            ranked,
            {
                "emotion1": "UNCERTAIN",
                "score1": 0,
                "emotion2": "UNCERTAIN",
                "score2": 0,
            },
        )

    def test_measure_features_includes_individual_corner_curves(self):
        landmarks = [
            SimpleNamespace(x=0.0, y=0.0)
            for _ in range(468)
        ]
        landmarks[61] = SimpleNamespace(x=0.2, y=0.45)
        landmarks[291] = SimpleNamespace(x=0.8, y=0.55)
        landmarks[13] = SimpleNamespace(x=0.5, y=0.3)
        landmarks[14] = SimpleNamespace(x=0.5, y=0.5)
        landmarks[70] = SimpleNamespace(x=0.0, y=0.1)
        landmarks[159] = SimpleNamespace(x=0.0, y=0.2)
        landmarks[145] = SimpleNamespace(x=0.0, y=0.3)
        landmarks[300] = SimpleNamespace(x=0.0, y=0.05)
        landmarks[386] = SimpleNamespace(x=0.0, y=0.2)
        landmarks[374] = SimpleNamespace(x=0.0, y=0.4)
        landmarks[33] = SimpleNamespace(x=0.2, y=0.4)
        landmarks[133] = SimpleNamespace(x=0.3, y=0.0)
        landmarks[263] = SimpleNamespace(x=0.8, y=0.5)
        landmarks[362] = SimpleNamespace(x=0.7, y=0.0)
        landmarks[107] = SimpleNamespace(x=0.25, y=0.0)
        landmarks[336] = SimpleNamespace(x=0.75, y=0.0)
        features = emotion_service._measure_features(landmarks)

        self.assertAlmostEqual(
            features["smile_curve"],
            (
                features["left_corner_curve"]
                + features["right_corner_curve"]
            ) / 2,
        )
        self.assertAlmostEqual(features["mouth"], 0.2)
        self.assertEqual(features["mouth_open"], features["mouth"])
        self.assertAlmostEqual(features["left_corner_curve"], -0.05)
        self.assertAlmostEqual(features["right_corner_curve"], -0.15)
        self.assertAlmostEqual(features["brow_asymmetry"], 0.05)
        self.assertAlmostEqual(
            features["head_tilt"],
            math.degrees(math.atan2(0.1, 0.6)),
        )
        self.assertAlmostEqual(features["inner_brow"], 0.5 / 0.6)
        self.assertAlmostEqual(
            features["eye_squint"],
            (
                0.1 / 0.1
                + 0.2 / 0.1
            ) / 2,
        )
        self.assertEqual(
            emotion_service._FEATURE_NAMES,
            (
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
            ),
        )

    def test_inner_brow_ratio_avoids_zero_face_width(self):
        landmarks = [
            SimpleNamespace(x=0.0, y=0.0)
            for _ in range(468)
        ]
        landmarks[107] = SimpleNamespace(x=0.1, y=0.0)
        features = emotion_service._measure_features(landmarks)

        self.assertAlmostEqual(features["inner_brow"], 0.1 / 1e-6)

    def test_baseline_stability_requires_enough_samples_and_low_variation(self):
        sample_count = emotion_service.AUTO_BASELINE_SAMPLES
        too_few_samples = [
            _features(0.10)
            for _ in range(sample_count - 1)
        ]
        stable_samples = [
            _features(0.10)
            for _ in range(sample_count)
        ]
        unstable_samples = [
            _features(0.10)
            for _ in range(sample_count)
        ]
        unstable_samples[-1]["mouth"] += (
            emotion_service.BASELINE_STABILITY_THRESHOLD + 0.001
        )

        self.assertFalse(
            emotion_service._baseline_is_stable(too_few_samples)
        )
        self.assertTrue(
            emotion_service._baseline_is_stable(stable_samples)
        )
        self.assertFalse(
            emotion_service._baseline_is_stable(unstable_samples)
        )

    def _analyze_with_features(self, analyzer, session_id, feature_sequence):
        feature_iter = iter(feature_sequence)
        with (
            patch.object(
                emotion_service.cv2,
                "imdecode",
                return_value=np.zeros((2, 2, 3), dtype=np.uint8),
            ),
            patch.object(
                emotion_service.cv2,
                "cvtColor",
                side_effect=lambda image, conversion: image,
            ),
            patch.object(
                emotion_service,
                "_measure_features",
                side_effect=lambda landmarks: next(feature_iter),
            ),
        ):
            return [
                analyzer.analyze(b"\x00", session_id)
                for _ in feature_sequence
            ]

    def _analyzer(self):
        analyzer = emotion_service.EmotionFrameAnalyzer()
        analyzer._face_mesh = FakeFaceMesh()
        return analyzer

    def test_auto_baseline_uses_configured_frames_and_enables_detection(self):
        analyzer = self._analyzer()
        baseline_samples = [
            _features(0.10, smile=0.05, mouth=0.02, eye=0.02)
            for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]
        samples = baseline_samples + [
            _features(0.12, smile=0.06, mouth=0.02, eye=0.02)
        ]

        try:
            results = self._analyze_with_features(
                analyzer,
                "auto-session",
                samples,
            )
        finally:
            analyzer.close()
        state = analyzer._sessions["auto-session"]
        self.assertEqual(
            results[-2]["calibration_status"],
            "auto_baseline",
        )
        self.assertFalse(results[-2]["ready"])
        self.assertEqual(state["mode"], "AUTO")
        self.assertEqual(
            state["baseline"],
            emotion_service._median_features(baseline_samples),
        )
        self.assertTrue(results[-1]["ready"])
        self.assertEqual(results[-1]["mode"], "AUTO")
        self.assertEqual(results[-1]["baseline_mode"], "AUTO_BASELINE")
        self.assertEqual(results[-1]["emotion1"], "HAPPY")

    def test_unstable_auto_baseline_is_provisional_and_enables_detection(self):
        analyzer = self._analyzer()
        unstable_samples = [
            _features(0.10, smile=0.05 + (index % 2) * 0.01, mouth=0.02)
            for index in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]
        next_frame = _features(0.10, mouth=0.025)

        try:
            results = self._analyze_with_features(
                analyzer,
                "stable-baseline-session",
                unstable_samples + [next_frame],
            )
        finally:
            analyzer.close()

        state = analyzer._sessions["stable-baseline-session"]
        self.assertEqual(
            results[emotion_service.AUTO_BASELINE_SAMPLES - 1][
                "calibration_status"
            ],
            "auto_baseline_provisional",
        )
        self.assertTrue(
            results[emotion_service.AUTO_BASELINE_SAMPLES - 1]["baseline_ready"]
        )
        self.assertFalse(
            results[emotion_service.AUTO_BASELINE_SAMPLES - 1]["baseline_stable"]
        )
        self.assertFalse(
            results[emotion_service.AUTO_BASELINE_SAMPLES - 1]["ready"]
        )
        self.assertTrue(results[-1]["baseline_ready"])
        self.assertTrue(results[-1]["ready"])
        self.assertEqual(state["baseline"]["mouth"], 0.02)

    def test_emotion_response_uses_the_last_frame_scores(self):
        analyzer = self._analyzer()
        samples = [
            _features(0.10)
            for _ in range(emotion_service.AUTO_BASELINE_SAMPLES + 2)
        ]
        first_scores = {
            "CALM": 100.0,
            "HAPPY": 0.0,
            "SURPRISE": 0.0,
            "SAD": 0.0,
            "TENSE": 0.0,
            "CONFUSED": 0.0,
        }
        second_scores = {
            "CALM": 20.87,
            "HAPPY": 0.0,
            "SURPRISE": 0.0,
            "SAD": 0.0,
            "TENSE": 128.86,
            "CONFUSED": 0.0,
        }

        try:
            with patch.object(
                emotion_service.emotion_detector,
                "predict",
                side_effect=[first_scores, second_scores],
            ):
                results = self._analyze_with_features(
                    analyzer,
                    "smoothing-session",
                    samples,
                )
        finally:
            analyzer.close()

        self.assertEqual(results[-1]["emotion1"], "TENSE")
        self.assertEqual(
            analyzer.latest_emotion("smoothing-session")["emotion1"],
            "TENSE",
        )

    def test_auto_baseline_stays_fixed_after_initialization(self):
        analyzer = self._analyzer()
        baseline_samples = [
            _features(0.10, mouth=0.02)
            for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]
        neutral_samples = [
            _features(0.10, mouth=0.04)
            for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]

        try:
            results = self._analyze_with_features(
                analyzer,
                "adaptive-session",
                baseline_samples + neutral_samples,
            )
        finally:
            analyzer.close()

        state = analyzer._sessions["adaptive-session"]
        self.assertEqual(results[-1]["calibration_status"], "auto_baseline")
        self.assertEqual(state["baseline"]["mouth"], 0.02)

    def test_auto_baseline_ignores_invalid_feature_frames(self):
        analyzer = self._analyzer()
        invalid_features = _features(0.10)
        invalid_features["mouth"] = float("nan")
        samples = [invalid_features] + [
            _features(0.10)
            for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]

        try:
            results = self._analyze_with_features(
                analyzer,
                "invalid-feature-session",
                samples,
            )
        finally:
            analyzer.close()

        self.assertEqual(
            results[-2]["calibration_status"],
            "collecting_baseline",
        )
        self.assertEqual(
            results[-2]["samples"],
            emotion_service.AUTO_BASELINE_SAMPLES - 1,
        )
        self.assertEqual(
            results[-1]["samples"],
            emotion_service.AUTO_BASELINE_SAMPLES,
        )
        self.assertTrue(results[-1]["baseline_ready"])

    def test_auto_baseline_excludes_open_mouth_and_closed_eye_frames(self):
        analyzer = self._analyzer()
        open_mouth = _features(0.10, mouth=0.026)
        closed_eye = _features(0.10, eye=0.004)
        boundary_samples = [
            _features(0.10, mouth=0.025, eye=0.005)
            for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]

        try:
            results = self._analyze_with_features(
                analyzer,
                "baseline-frame-filter-session",
                [open_mouth, closed_eye] + boundary_samples,
            )
        finally:
            analyzer.close()

        state = analyzer._sessions["baseline-frame-filter-session"]
        self.assertEqual(results[0]["samples"], 0)
        self.assertEqual(results[1]["samples"], 0)
        self.assertTrue(results[-1]["baseline_ready"])
        self.assertEqual(
            len(state["baseline_samples"]),
            emotion_service.AUTO_BASELINE_SAMPLES,
        )
        self.assertEqual(state["baseline"]["mouth"], 0.025)
        self.assertEqual(state["baseline"]["eye"], 0.005)

    def test_personal_calibration_is_optional_and_uses_validated_profiles(self):
        analyzer = self._analyzer()
        baseline_samples = [
            _features(0.10) for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
        ]
        initial_results = self._analyze_with_features(
            analyzer,
            "personal-session",
            baseline_samples,
        )
        self.assertEqual(initial_results[-1]["mode"], "AUTO")
        self.assertEqual(initial_results[-1]["baseline_mode"], "AUTO_BASELINE")
        analyzer._sessions["personal-session"]["latest_result"] = {
            "emotion1": "CALM",
            "score1": 100,
            "emotion2": "CALM",
            "score2": 0,
        }
        analyzer._sessions["personal-session"]["latest_result_at"] = (
            time.monotonic()
        )
        progress = analyzer.start_personal_calibration("personal-session")
        self.assertEqual(progress["calibration_status"], "collecting")
        self.assertIsNone(
            analyzer._sessions["personal-session"]["latest_result"]
        )

        personal_samples = []
        for curve in (0.10, 0.12, 0.08):
            personal_samples.extend(
                [_features(curve)] *
                emotion_service._PERSONAL_CALIBRATION_SAMPLE_COUNT
            )

        try:
            results = self._analyze_with_features(
                analyzer,
                "personal-session",
                personal_samples,
            )
        finally:
            analyzer.close()

        state = analyzer._sessions["personal-session"]
        self.assertEqual(state["mode"], "PERSONALIZED")
        self.assertFalse(results[0]["ready"])
        self.assertEqual(results[-1]["calibration_status"], "complete")
        self.assertTrue(results[-1]["profile_order_validated"])
        self.assertTrue(results[-1]["ready"])
        self.assertEqual(results[-1]["baseline_mode"], "PERSONALIZED")

    def test_invalid_optional_calibration_falls_back_to_auto_baseline(self):
        analyzer = self._analyzer()
        self._analyze_with_features(
            analyzer,
            "invalid-personal-session",
            [
                _features(0.10)
                for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
            ],
        )
        analyzer.start_personal_calibration("invalid-personal-session")
        personal_samples = []
        for curve in (0.10, 0.09, 0.08):
            personal_samples.extend(
                [_features(curve)] *
                emotion_service._PERSONAL_CALIBRATION_SAMPLE_COUNT
            )

        try:
            results = self._analyze_with_features(
                analyzer,
                "invalid-personal-session",
                personal_samples,
            )
        finally:
            analyzer.close()

        state = analyzer._sessions["invalid-personal-session"]
        self.assertEqual(results[-1]["calibration_status"], "invalid")
        self.assertFalse(results[-1]["profile_order_validated"])
        self.assertEqual(state["mode"], "AUTO")
        self.assertEqual(state["profiles"], {})
        self.assertTrue(results[-1]["ready"])

    def test_personal_calibration_rejects_insufficient_profile_ranges(self):
        analyzer = self._analyzer()
        self._analyze_with_features(
            analyzer,
            "small-range-session",
            [
                _features(0.10)
                for _ in range(emotion_service.AUTO_BASELINE_SAMPLES)
            ],
        )
        analyzer.start_personal_calibration("small-range-session")
        personal_samples = []
        for curve in (0.10, 0.101, 0.099):
            personal_samples.extend(
                [_features(curve)] *
                emotion_service._PERSONAL_CALIBRATION_SAMPLE_COUNT
            )

        try:
            results = self._analyze_with_features(
                analyzer,
                "small-range-session",
                personal_samples,
            )
        finally:
            analyzer.close()

        state = analyzer._sessions["small-range-session"]
        self.assertEqual(results[-1]["calibration_status"], "invalid")
        self.assertEqual(state["mode"], "AUTO")
        self.assertEqual(state["profiles"], {})

    def test_personal_calibration_requires_auto_baseline(self):
        analyzer = self._analyzer()
        try:
            with self.assertRaises(ValueError):
                analyzer.start_personal_calibration("missing-session")
        finally:
            analyzer.close()

    def test_personal_strength_thresholds_drive_happy_and_sad(self):
        detector = EmotionDetector()
        happy = detector.predict(
            0.0, 0.0, 0.0, 0.01, 0.01,
            smile_strength=0.5,
            down_strength=0.0,
        )
        sad = detector.predict(
            0.01, 0.01, 0.0, -0.01, -0.01,
            smile_strength=0.0,
            down_strength=0.5,
        )

        self.assertGreater(happy["HAPPY"], 0.0)
        self.assertGreater(sad["SAD"], 0.0)
        self.assertEqual(sad["HAPPY"], 0.0)

    def test_open_mouth_and_eyes_do_not_change_sad_down_strength(self):
        detector = EmotionDetector()
        emotions = detector.predict(
            0.02, 0.02, 0.0, -0.01, -0.01,
            smile_strength=0.0,
            down_strength=0.5,
        )

        self.assertAlmostEqual(emotions["SAD"], 35.0)
        self.assertAlmostEqual(emotions["SURPRISE"], 60.6)

    def test_open_mouth_without_open_eyes_does_not_change_sad_down_strength(self):
        detector = EmotionDetector()
        emotions = detector.predict(
            0.02, 0.0, 0.0, -0.01, -0.01,
            smile_strength=0.0,
            down_strength=0.5,
        )

        self.assertAlmostEqual(emotions["SAD"], 35.0)
        self.assertEqual(emotions["SURPRISE"], 0.0)

    def test_surprise_requires_both_open_mouth_and_eyes(self):
        detector = EmotionDetector()
        mouth_only = detector.predict(
            0.02, 0.0, 0.0, 0.0, 0.0,
        )
        eyes_only = detector.predict(
            0.0, 0.01, 0.0, 0.0, 0.0,
        )
        mouth_and_eyes = detector.predict(
            0.02, 0.01, 0.0, 0.0, 0.0,
        )

        self.assertEqual(mouth_only["SURPRISE"], 0.0)
        self.assertEqual(eyes_only["SURPRISE"], 0.0)
        self.assertAlmostEqual(mouth_and_eyes["SURPRISE"], 42.6)

    def test_confused_requires_brow_asymmetry_and_head_tilt(self):
        detector = EmotionDetector()
        brow_only = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            brow_asymmetry_change=0.005,
        )
        tilt_only = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            head_tilt_change=10.0,
        )
        both_features = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            brow_asymmetry_change=0.005,
            head_tilt_change=-10.0,
        )

        self.assertEqual(brow_only["CONFUSED"], 0.0)
        self.assertEqual(tilt_only["CONFUSED"], 0.0)
        self.assertAlmostEqual(both_features["CONFUSED"], 12.5)

    def test_sad_uses_down_curve_without_mouth_contraction(self):
        detector = EmotionDetector()
        curve_only = detector.predict(
            0.0, 0.0, 0.0, 0.0, -0.02,
        )
        curve_and_contraction = detector.predict(
            0.0, 0.0, 0.0, -0.01, -0.02,
        )

        self.assertGreater(curve_only["SAD"], 0.0)
        self.assertGreater(curve_and_contraction["SAD"], 0.0)

    def test_sad_uses_both_corner_drops_for_bounded_bonus(self):
        detector = EmotionDetector()
        both_corners_down = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.004,
            right_corner_change=-0.004,
        )
        one_corner_down = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.02,
            right_corner_change=0.0,
        )
        capped_bonus = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.02,
            right_corner_change=-0.02,
        )

        self.assertAlmostEqual(both_corners_down["SAD"], 5.0)
        self.assertEqual(one_corner_down["SAD"], 0.0)
        self.assertEqual(capped_bonus["SAD"], 20.0)

    def test_sad_corner_bonus_requires_both_corners_above_minimum(self):
        detector = EmotionDetector()
        tiny_one_corner = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.0004,
            right_corner_change=-0.004,
        )
        both_above_minimum = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.004,
            right_corner_change=-0.004,
        )

        self.assertEqual(tiny_one_corner["SAD"], 0.0)
        self.assertAlmostEqual(both_above_minimum["SAD"], 5.0)

    def test_sad_corner_bonus_requires_one_strong_and_one_minor_drop(self):
        detector = EmotionDetector()
        strong_and_minor = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.004,
            right_corner_change=-0.001,
        )
        weak_pair = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            down_strength=0.0,
            left_corner_change=-0.002,
            right_corner_change=-0.001,
        )

        self.assertAlmostEqual(strong_and_minor["SAD"], 1.25)
        self.assertEqual(weak_pair["SAD"], 0.0)

    def test_sad_and_surprise_reduce_calm(self):
        detector = EmotionDetector()
        strong_sad = detector.predict(
            0.0, 0.0, 0.0, 0.0, -0.01,
        )
        mild_sad = detector.predict(
            0.0, 0.0, 0.0, 0.0, -0.006,
        )
        surprise = detector.predict(
            0.02, 0.01, 0.0, 0.0, 0.0,
        )

        self.assertGreaterEqual(strong_sad["SAD"], 15.0)
        self.assertAlmostEqual(strong_sad["CALM"], 8.64)
        self.assertLess(mild_sad["SAD"], 15.0)
        self.assertEqual(mild_sad["CALM"], 60.0)
        self.assertGreaterEqual(surprise["SURPRISE"], 20.0)
        self.assertEqual(surprise["CALM"], 6.0)

    def test_happy_uses_personalized_strength_and_bounded_smile_bonus(self):
        detector = EmotionDetector()
        happy = detector.predict(
            0.0, 0.0, 0.0, 0.04, 0.02,
            smile_strength=0.5,
            down_strength=0.0,
        )
        clamped_happy = detector.predict(
            0.0, 0.0, 0.0, 0.04, 0.02,
            smile_strength=2.0,
            down_strength=0.0,
        )
        legacy_happy = detector.predict(
            0.0, 0.0, 0.0, 0.01, 0.01,
        )

        self.assertEqual(happy["HAPPY"], 55.0)
        self.assertEqual(clamped_happy["HAPPY"], 90.0)
        self.assertAlmostEqual(legacy_happy["HAPPY"], 47.5)

    def test_sad_uses_personalized_strength_and_caps_score(self):
        detector = EmotionDetector()
        sad = detector.predict(
            0.0, 0.0, 0.0, -0.03, -0.02,
            smile_strength=0.0,
            down_strength=0.5,
        )
        clamped_sad = detector.predict(
            0.0, 0.0, 0.0, -0.03, -0.02,
            smile_strength=0.0,
            down_strength=2.0,
        )
        legacy_sad = detector.predict(
            0.0, 0.0, 0.0, -0.01, -0.01,
        )

        self.assertEqual(sad["SAD"], 35.0)
        self.assertEqual(clamped_sad["SAD"], 80.0)
        self.assertAlmostEqual(legacy_sad["SAD"], 36.0)

    def test_tense_requires_eye_narrowing_and_a_brow_signal(self):
        detector = EmotionDetector()
        brow_only = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            inner_brow_change=-0.005,
        )
        eye_only = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            eye_squint_change=-0.006,
        )
        furrow_and_narrow = detector.predict(
            0.0, 0.0, 0.0, 0.0, 0.0,
            inner_brow_change=-0.005,
            eye_squint_change=-0.006,
        )
        lower_and_narrow = detector.predict(
            0.0, 0.0, -0.006, 0.0, 0.0,
            eye_squint_change=-0.006,
        )

        self.assertEqual(brow_only["TENSE"], 0.0)
        self.assertEqual(eye_only["TENSE"], 0.0)
        self.assertAlmostEqual(furrow_and_narrow["TENSE"], 14.7)
        self.assertAlmostEqual(lower_and_narrow["TENSE"], 10.8)

    def test_neutral_requires_at_least_four_features_near_baseline(self):
        detector = EmotionDetector()
        four_neutral = detector.predict(
            0.01, 0.0, 0.0, 0.0, 0.0,
        )
        three_neutral = detector.predict(
            0.01, 0.01, 0.0, 0.0, 0.0,
        )

        self.assertEqual(four_neutral["CALM"], 60.0)
        self.assertLess(three_neutral["CALM"], 60.0)


if __name__ == "__main__":
    unittest.main()
