import { apiRequest } from "../api/apiClient.js";
import { getActiveSession } from "./sessions.js";

export async function updateEmotionPanel() {
    try {
        const sessionId = getActiveSession()?.session_id;
        if (!sessionId) {
            throw new Error("請先開始或選擇進行中的 Session。");
        }

        const result = await apiRequest(
            `/api/emotion?session_id=${encodeURIComponent(sessionId)}`,
        );

        console.log(
            "Emotion API:",
            result
        );

        const emotionData =
            result.data;

    if (!emotionData) return;

        // Avatar同步
        updateAvatarEmotion(
            emotionData.emotion1
        );

        document.getElementById(
            "emotion_name_1"
        ).textContent =
            emotionData.emotion1;

        document.getElementById(
            "emotion_score_1"
        ).textContent =
            `${emotionData.score1}%`;

        document.getElementById(
            "emotion_bar_1"
        ).style.width =
            `${emotionData.score1}%`;

        document.getElementById(
            "emotion_name_2"
        ).textContent =
            emotionData.emotion2;

        document.getElementById(
            "emotion_score_2"
        ).textContent =
            `${emotionData.score2}%`;

        document.getElementById(
            "emotion_bar_2"
        ).style.width =
            `${emotionData.score2}%`;
    } catch (error) {

        console.error(
            "Emotion API Error",
            error
        );

    }

}
function updateAvatarEmotion(
    emotion
) {

    const mouth =
        document.getElementById(
            "avatar_mouth"
        );

    const leftEye =
        document.getElementById(
            "left_eye"
        );

    const rightEye =
        document.getElementById(
            "right_eye"
        );

    const leftBrow =
        document.getElementById(
            "left_brow"
        );

    const rightBrow =
        document.getElementById(
            "right_brow"
        );

    if (
        !mouth ||
        !leftEye ||
        !rightEye
    ) return;

    // 重設預設值

    mouth.setAttribute(
        "d",
        "M92 112 Q100 120 108 112"
    );

    leftEye.setAttribute(
        "r",
        "4"
    );

    rightEye.setAttribute(
        "r",
        "4"
    );

    if (leftBrow) {

        leftBrow.setAttribute(
            "y1",
            "82"
        );

        leftBrow.setAttribute(
            "y2",
            "82"
        );

    }

    if (rightBrow) {

        rightBrow.setAttribute(
            "y1",
            "82"
        );

        rightBrow.setAttribute(
            "y2",
            "82"
        );

    }

    switch (emotion) {

        case "HAPPY":

            mouth.setAttribute(
                "d",
                "M88 108 Q100 128 112 108"
            );

            break;

        case "SURPRISE":

            mouth.setAttribute(
                "d",
                "M95 106 Q100 128 105 106"
            );

            leftEye.setAttribute(
                "r",
                "5"
            );

            rightEye.setAttribute(
                "r",
                "5"
            );

            if (leftBrow) {

                leftBrow.setAttribute(
                    "y1",
                    "75"
                );

                leftBrow.setAttribute(
                    "y2",
                    "75"
                );

            }

            if (rightBrow) {

                rightBrow.setAttribute(
                    "y1",
                    "75"
                );

                rightBrow.setAttribute(
                    "y2",
                    "75"
                );

            }

            break;

        case "ANXIETY":

            mouth.setAttribute(
                "d",
                "M88 118 Q100 102 112 118"
            );

            if (leftBrow) {

                leftBrow.setAttribute(
                    "y1",
                    "76"
                );

                leftBrow.setAttribute(
                    "y2",
                    "76"
                );

            }

            if (rightBrow) {

                rightBrow.setAttribute(
                    "y1",
                    "76"
                );

                rightBrow.setAttribute(
                    "y2",
                    "76"
                );

            }

            break;

        default:

            break;
    }
}