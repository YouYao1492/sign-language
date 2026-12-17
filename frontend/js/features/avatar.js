export function simulateAvatarSign(text) {
    const leftArm = document.getElementById("left_arm");
    const rightArm = document.getElementById("right_arm");
    const avatarStatus = document.getElementById("avatar_status");

    leftArm.classList.add("signing-left");
    rightArm.classList.add("signing-right");

    avatarStatus.innerText = `🤟 比手語中：${text}`;
    avatarStatus.className =
        "text-xs text-center text-emerald-300 font-bold bg-emerald-950/80 py-1.5 rounded-lg border border-emerald-500/50 animate-pulse";

    setTimeout(() => {
        leftArm.classList.remove("signing-left");
        rightArm.classList.remove("signing-right");
        avatarStatus.innerText = "準備翻譯中...";
        avatarStatus.className =
            "text-xs text-center text-slate-300 font-medium bg-slate-900/80 py-1.5 rounded-lg border border-slate-700/60";
    }, 3500);
}
export function updateAvatarEmotion(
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
        !rightEye ||
        !leftBrow ||
        !rightBrow
    ) {
        console.warn(
            "Avatar elements not found"
        );
        return;
    }

    switch (emotion) {

        case "HAPPY":

            mouth.setAttribute(
                "d",
                "M82 105 Q100 135 118 105"
            );

            break;

        case "SAD":
            mouth.setAttribute(
                "d",
                "M88 120 Q100 105 112 120"
            );
            break;

        case "SURPRISE":

            mouth.setAttribute(
                "d",
                "M90 100 Q100 145 110 100"
            );

            leftEye.setAttribute(
                "r",
                "6"
            );

            rightEye.setAttribute(
                "r",
                "6"
            );

            break;

        case "TENSE":

            mouth.setAttribute(
                "d",
                "M82 122 Q100 95 118 122"
            );
            break;

        case "CONFUSED":

            mouth.setAttribute(
                "d",
                "M90 115 Q100 119 110 113"
            );

            if (leftBrow) {
                leftBrow.setAttribute("y1", "75");
                leftBrow.setAttribute("y2", "75");
            }

            if (rightBrow) {
                rightBrow.setAttribute("y1", "82");
                rightBrow.setAttribute("y2", "82");
            }

            break;

        default:

            mouth.setAttribute(
                "d",
                "M92 112 Q100 120 108 112"
            );
    }
}
