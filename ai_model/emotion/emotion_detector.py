class EmotionDetector:

    def predict(
        self,
        mouth_change,
        eye_change,
        eyebrow_change,
        smile_change,
        smile_curve_change,
    ):

        # 嘴巴張開程度
        mouth_open = max(0.0, mouth_change)

        # 眼睛張開變化
        eye_open = max(0.0, eye_change)

        # 嘴角向兩側拉伸
        smile_width = max(0.0, smile_change)

        # 嘴角相對上揚
        smile_up = max(0.0, smile_curve_change)

        # 眉眼變化
        brow_change = max(0.0, eyebrow_change)

        # 驚訝：張嘴、睜眼
        surprise = (
            mouth_open * 4500
            + eye_open * 1200
        )

        # 開心：嘴角拉伸、相對上揚
        happy = (
            smile_width * 3500
            + smile_up * 3500
        )

        # 緊繃表情提示
        tense = (
            brow_change * 1200
            + eye_open * 400
        )

        # 平靜：特徵接近 Baseline
        calm = (
            60
            - abs(mouth_change) * 2000
            - abs(eye_change) * 1200
            - abs(smile_change) * 1200
            - abs(smile_curve_change) * 1200
        )

        return {
            "SURPRISE": max(0.0, surprise),
            "HAPPY": max(0.0, happy),
            "TENSE": max(0.0, tense),
            "CALM": max(0.0, calm),
        }