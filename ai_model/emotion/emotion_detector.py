SMILE_UP_THRESHOLD = 0.003
SMILE_WIDTH_THRESHOLD = 0.005
SAD_THRESHOLD = 0.004
MOUTH_OPEN_THRESHOLD = 0.008
EYE_OPEN_THRESHOLD = 0.003
MOUTH_DOWN_THRESHOLD = 0.004
PERSONAL_SMILE_STRENGTH_THRESHOLD = 0.2
PERSONAL_DOWN_STRENGTH_THRESHOLD = 0.15


class EmotionDetector:

    def predict(
        self,
        mouth_change,
        eye_change,
        eyebrow_change,
        smile_change,
        smile_curve_change,
        smile_strength=None,
        down_strength=None,
        left_corner_change=None,
        right_corner_change=None,
        brow_asymmetry_change=None,
        head_tilt_change=None,
        inner_brow_change=None,
        eye_squint_change=None,
    ):

        # 取得正向變化
        smile_width = max(0.0, smile_change)

        smile_up = (
            max(0.0, smile_curve_change)
            if smile_strength is None
            else max(0.0, smile_strength)
        )
        smile_down = (
            max(0.0, -smile_curve_change)
            if down_strength is None
            else max(0.0, down_strength)
        )

        smile_up_threshold = (
            SMILE_UP_THRESHOLD
            if smile_strength is None
            else PERSONAL_SMILE_STRENGTH_THRESHOLD
        )
        smile_down_threshold = (
            MOUTH_DOWN_THRESHOLD
            if down_strength is None
            else PERSONAL_DOWN_STRENGTH_THRESHOLD
        )
        sad_threshold = (
            SAD_THRESHOLD
            if down_strength is None
            else PERSONAL_DOWN_STRENGTH_THRESHOLD
        )

        # ============================
        # SURPRISE
        # ============================
        mouth_open = max(0.0, mouth_change)
        eye_open = max(0.0, eye_change)

        mouth_strength = max(
            0.0,
            mouth_open - MOUTH_OPEN_THRESHOLD
        )
        eye_strength = max(
            0.0,
            eye_open - EYE_OPEN_THRESHOLD
        )

        if mouth_strength > 0 and eye_strength > 0:
            surprise = (
                mouth_strength * 2500
                + eye_strength * 1800
            )
        else:
            surprise = 0.0

        # 開心：嘴角上揚與橫向拉伸必須同時超過門檻
        is_smiling = (
            smile_up > smile_up_threshold
            and smile_curve_change > 0
            and smile_change > SMILE_WIDTH_THRESHOLD
        )

        if is_smiling:
            if smile_strength is not None:
                happy = min(1.0, max(0.0, smile_strength)) * 70
                happy += min(
                    20.0,
                    max(
                        0.0,
                        smile_change - SMILE_WIDTH_THRESHOLD
                    ) * 1000
                )
            else:
                happy = (
                    max(
                        0.0,
                        smile_up - SMILE_UP_THRESHOLD
                    ) * 5000
                    + max(
                        0.0,
                        smile_width - SMILE_WIDTH_THRESHOLD
                    ) * 2500
                )
        else:
            happy = 0.0

        # ============================
        # SAD：嘴角下垂表情
        # ============================
        if smile_down > sad_threshold:
            if down_strength is not None:
                excess = (
                    down_strength
                    - PERSONAL_DOWN_STRENGTH_THRESHOLD
                )
                sad = min(
                    80.0,
                    max(0.0, excess) * 100
                )
            else:
                excess = smile_down - SAD_THRESHOLD
                sad = min(
                    80.0,
                    max(0.0, excess) * 6000
                )
        else:
            sad = 0.0

        # ============================
        # SAD：左右嘴角下垂輔助
        # ============================
        left_down = max(
            0.0,
            -(left_corner_change or 0.0)
        )

        right_down = max(
            0.0,
            -(right_corner_change or 0.0)
        )

        average_down = (
            left_down + right_down
        ) / 2

        # 至少一側明顯下降，另一側也有下降
        both_down = (
            max(left_down, right_down) > 0.003
            and min(left_down, right_down) > 0.0005
        )

        if both_down:
            sad_bonus = (
                max(
                    0.0,
                    average_down - 0.002
                )
            ) * 2500

            sad += min(20.0, sad_bonus)

        # 嘴角明顯下垂時，降低 HAPPY
        if smile_down > smile_down_threshold:
            happy = 0.0

        # ============================
        # TENSE：眉眼緊繃表情
        # ============================

        brow_furrow = max(
            0.0,
            -(inner_brow_change or 0.0)
        )

        eye_narrow = max(
            0.0,
            -(eye_squint_change or 0.0)
        )

        # 眉毛向下變化
        brow_lower = max(
            0.0,
            -eyebrow_change
        )

        BROW_FURROW_THRESHOLD = 0.002
        EYE_NARROW_THRESHOLD = 0.002
        BROW_LOWER_THRESHOLD = 0.003

        # 眼睛瞇起，而且有眉毛靠近或眉毛下壓
        is_tense = (
            eye_narrow > EYE_NARROW_THRESHOLD
            and (
                brow_furrow > BROW_FURROW_THRESHOLD
                or brow_lower > BROW_LOWER_THRESHOLD
            )
        )

        if is_tense:
            tense = (
                max(
                    0.0,
                    brow_furrow - BROW_FURROW_THRESHOLD
                ) * 2500
                + max(
                    0.0,
                    eye_narrow - EYE_NARROW_THRESHOLD
                ) * 1800
                + max(
                    0.0,
                    brow_lower - BROW_LOWER_THRESHOLD
                ) * 1200
            )
        else:
            tense = 0.0

        # 若沒有明確微笑特徵，不允許 HAPPY 競爭第一名
        if not is_smiling:
            happy = 0.0

        # 自然表情容許誤差
        MOUTH_DEADZONE = 0.003
        EYE_DEADZONE = 0.003
        BROW_DEADZONE = 0.003
        SMILE_DEADZONE = 0.003
        CURVE_DEADZONE = 0.003

        curve_is_neutral = (
            abs(smile_curve_change) < CURVE_DEADZONE
            if smile_strength is None and down_strength is None
            else (
                smile_up <= smile_up_threshold
                and smile_down <= sad_threshold
            )
        )
        neutral_features = [
            abs(mouth_change) < MOUTH_DEADZONE,
            abs(eye_change) < EYE_DEADZONE,
            abs(eyebrow_change) < BROW_DEADZONE,
            abs(smile_change) < SMILE_DEADZONE,
            curve_is_neutral,
        ]
        is_neutral = sum(neutral_features) >= 4

        if is_neutral:
            calm = 60.0
            happy = 0.0
        else:
            calm = max(
                0.0,
                45.0
                - abs(mouth_change) * 1500
                - abs(smile_curve_change) * 1500
            )

        # 嘴角下垂表情明顯時，不應仍視為完全中性
        if sad >= 15.0:
            is_neutral = False
            calm = min(calm, max(0.0, sad * 0.6))

        # 嘴角下垂明顯時，降低 CALM
        if sad >= 15.0:
            calm *= 0.4

        # 明顯驚訝時，降低 CALM
        if surprise >= 20.0:
            calm *= 0.4

        # ============================
        # CONFUSED：疑惑相關表情特徵
        # ============================
        brow_asymmetry = max(
            0.0,
            brow_asymmetry_change or 0.0
        )

        head_tilt = abs(
            head_tilt_change or 0.0
        )

        BROW_ASYMMETRY_THRESHOLD = 0.003
        HEAD_TILT_THRESHOLD = 5.0

        # 同時出現眉毛不對稱及頭部傾斜才提高分數
        if (
            brow_asymmetry > BROW_ASYMMETRY_THRESHOLD
            and head_tilt > HEAD_TILT_THRESHOLD
        ):
            confused = (
                (brow_asymmetry - BROW_ASYMMETRY_THRESHOLD) * 2500
                + (head_tilt - HEAD_TILT_THRESHOLD) * 1.5
            )
        else:
            confused = 0.0

        # 明顯嘴角下垂時降低 CALM
        if sad >= 20.0:
            calm = min(
                calm,
                sad * 0.6
            )
        # 明確符合眉眼緊繃條件時，降低 CALM
        if is_tense and tense >= 25:
            calm = min(
                calm,
                tense * 0.8
            )

        return {
            "CALM": calm,
            "HAPPY": max(0.0, happy),
            "SURPRISE": max(0.0, surprise),
            "SAD": max(0.0, sad),
            "TENSE": max(0.0, tense),
            "CONFUSED": max(0.0, confused),
        }