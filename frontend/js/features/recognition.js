import {
    updateAvatarEmotion
}
from "./avatar.js";
import {
  createRecognitionFormData,
  recognizeSign,
} from "../api/recognizeApi.js";
import {
  analyzeEmotionFrame as requestEmotionFrame,
  startPersonalEmotionCalibration,
} from "../api/emotionApi.js";
import { getSession } from "../api/sessionApi.js";
import {
  captureCameraVideo,
  captureFrame,
  getCameraStream,
} from "./camera.js";
import { appendChatMessage } from "./chat.js";
import { getActiveSession } from "./sessions.js";

let isRecognitionInProgress = false;
let isEmotionFrameInProgress = false;
let emotionFrameInterval = null;

const DEMO_MODE = true;

const EMOTION_LABELS = Object.freeze({
  HAPPY: "開心",
  SAD: "難過",
  SURPRISE: "驚訝",
  TENSE: "緊繃",
  CALM: "平靜",
  CONFUSED: "疑惑",
  UNCERTAIN: "不確定",
});

function formatRecognizedText(text, emotionData) {
  const label = EMOTION_LABELS[emotionData?.emotion1];

  if (!label) {
    return text;
  }

  return `${text}（${label}）`;
}

async function verifyActiveSession() {

     if (DEMO_MODE) {
        return {
            session_id: "demo",
            scenario_id: "medical",
            language: "zh-TW",
            status: "active"
        };
    }

    const session = getActiveSession();

    if (!session?.session_id) {

        throw new Error(
            "請先開始服務或選擇進行中的 Session，再進行辨識。"
        );

    }

    const sessionResponse =
        await getSession(
            session.session_id
        );

    const validSession =
        sessionResponse.data;

    if (
          !DEMO_MODE &&
          session.session_id !== expectedSessionId
      ) {

          throw new Error(
              "目前 Session 已變更，請重新開始辨識。"
          );

      }

    if (
        validSession?.session_id !==
        session.session_id
    ) {

        throw new Error(
            "無法確認目前 Session，請重新選擇服務。"
        );

    }

    if (
        validSession.status !== "active"
    ) {

        throw new Error(
            "目前 Session 已結束，請開始或選擇進行中的服務。"
        );

    }

    return validSession;
}

function setRecognitionLoading(
    isLoading,
    message
) {

    const button =
        document.getElementById(
            "recognize_btn"
        );

    if (button) {

        button.disabled = isLoading;

        button.innerText =
            isLoading
                ? "辨識中..."
                : "錄影 3 秒並辨識";

        button.setAttribute(
            "aria-busy",
            String(isLoading)
        );

    }

    if (message) {

        document.getElementById(
            "result_text"
        ).innerText = message;

    }
}

async function runRecognition(operation) {
  if (isRecognitionInProgress) return null;
  isRecognitionInProgress = true;
  setRecognitionLoading(true);

  try {
    return await operation();
  } finally {
    isRecognitionInProgress = false;
    setRecognitionLoading(false);
  }
}

function updateEmotionPanel(emotionData) {
  document.getElementById("emotion_name_1").textContent =
    emotionData.emotion1;
  document.getElementById("emotion_score_1").textContent =
    `${Math.round(emotionData.score1)}%`;
  document.getElementById("emotion_bar_1").style.width =
    `${Math.min(Math.round(emotionData.score1), 100)}%`;
  document.getElementById("emotion_name_2").textContent =
    emotionData.emotion2;
  document.getElementById("emotion_score_2").textContent =
    `${Math.round(emotionData.score2)}%`;
  document.getElementById("emotion_bar_2").style.width =
    `${Math.min(Math.round(emotionData.score2), 100)}%`;
  updateAvatarEmotion(emotionData.emotion1);
}

function updateEmotionCalibrationStatus(data) {
  const statusElement = document.getElementById("emotion_calibration_status");
  if (!statusElement) return;

  const calibrationButton = document.getElementById(
    "calibrate_emotion_btn",
  );
  if (calibrationButton) {
    calibrationButton.disabled =
      !data.baseline_ready || data.mode === "PERSONAL_CALIBRATION";
    calibrationButton.textContent =
      data.mode === "PERSONALIZED"
        ? "🎯 重新進行個人化校正"
        : "🎯 提高辨識準確度";
  }

  if (data.calibration_status === "invalid") {
    statusElement.textContent =
      data.calibration_error || "校正順序不符，請重新校正。";
    return;
  }

  if (data.calibration_status === "collecting_baseline") {
    statusElement.textContent =
      `背景建立 AUTO_BASELINE：有效影格 ` +
      `(${data.samples}/${data.required_samples})`;
    return;
  }

  if (data.calibration_status === "auto_baseline_provisional") {
    statusElement.textContent =
      "情緒辨識已啟動；可選擇個人化校正以提高辨識準確度。";
    return;
  }

  if (data.calibration_status === "collecting") {
    statusElement.textContent =
      `個人化校正 ${data.stage_index}/${data.stage_count}：` +
      `${data.stage_prompt} (${data.samples}/${data.required_samples})`;
    return;
  }

  if (data.calibration_status === "complete" && data.profile_order_validated) {
    statusElement.textContent =
      "個人化校正完成，已切換為 PERSONALIZED（SMILE > NEUTRAL > MOUTH_DOWN 驗證通過）";
    return;
  }

  if (data.calibration_status === "complete") {
    statusElement.textContent = "校正完成，但未確認表情方向順序";
    return;
  }

  if (data.calibration_status === "auto_baseline") {
    statusElement.textContent = "AUTO_BASELINE 已建立，情緒辨識已啟動。";
  }
}

async function beginPersonalEmotionCalibration() {
  const calibrationButton = document.getElementById(
    "calibrate_emotion_btn",
  );
  const statusElement = document.getElementById("emotion_calibration_status");
  const sessionId =
    getActiveSession()?.session_id || (DEMO_MODE ? "demo" : null);

  if (!sessionId || !calibrationButton) return;

  calibrationButton.disabled = true;
  try {
    const response = await startPersonalEmotionCalibration(sessionId);
    if (response?.data) updateEmotionCalibrationStatus(response.data);
  } catch (error) {
    if (statusElement) {
      statusElement.textContent =
        error.message || "無法開始個人化校正，請稍後再試。";
    }
    calibrationButton.disabled = false;
    console.error("個人化校正啟動失敗:", error);
  }
}

async function analyzeEmotionFrame(frame, sessionId) {
  const response = await requestEmotionFrame(frame, sessionId);
  const currentSessionId =
    getActiveSession()?.session_id || (DEMO_MODE ? "demo" : null);

  if (currentSessionId !== sessionId || !response?.data) return;

  updateEmotionCalibrationStatus(response.data);
  if (response.data.ready) updateEmotionPanel(response.data);
}

async function analyzeEmotionSafely() {
  if (isEmotionFrameInProgress) return;

  const sessionId =
    getActiveSession()?.session_id || (DEMO_MODE ? "demo" : null);
  if (!getCameraStream()?.active || !sessionId) return;

  isEmotionFrameInProgress = true;
  try {
    const frame = captureFrame();
    await analyzeEmotionFrame(frame, sessionId);
  } catch (error) {
    console.error("即時情緒辨識失敗:", error);
  } finally {
    isEmotionFrameInProgress = false;
  }
}

function startEmotionFrameAnalysis() {
  if (emotionFrameInterval !== null) return;

  emotionFrameInterval = setInterval(analyzeEmotionSafely, 500);
}

async function submitVideo(video, expectedSessionId) {
  const resultText = document.getElementById("result_text");

    try {
        const session = await verifyActiveSession();
        console.log(
            "SESSION",
            session
        );
    if (
        !DEMO_MODE &&
        getActiveSession()?.session_id !== expectedSessionId
    ) {

        throw new Error(
            "目前 Session 已變更，請重新開始辨識。"
        );

}
   const formData =
    createRecognitionFormData(
        video,
        session
    );

    setRecognitionLoading(
        true,
        "正在送出影片並辨識手語..."
    );

    const responseData =
        await recognizeSign(formData);

    const emotionData =
        responseData?.data?.emotion;
    console.log(
        "EMOTION DATA",
        emotionData
    );

    if (emotionData) {
      updateEmotionPanel(emotionData);
    }

    const responseText =
        responseData?.data?.text;
    

    if (typeof responseText !== "string" || !responseText.trim()) {
      throw new Error("辨識未回傳文字結果，請重試。");
    }
    const recognizedText = formatRecognizedText(
      responseText.trim(),
      emotionData,
    );

    if (getActiveSession()?.session_id !== expectedSessionId) {
      return recognizedText;
    }

    resultText.innerText = recognizedText;
    appendChatMessage("聽障使用者 (手語辨識)", recognizedText, false);
    return recognizedText;
  } catch (error) {
    if (
      !expectedSessionId ||
      getActiveSession()?.session_id === expectedSessionId
    ) {
      resultText.innerText = error.message || "辨識失敗，請稍後再試。";
    }
    throw error;
  }
}

export async function recognizeVideo(video) {
  const sessionId = getActiveSession()?.session_id;
  return runRecognition(() => submitVideo(video, sessionId));
}

export async function recognizeFromCamera() {
  const resultText = document.getElementById("result_text");
  const sessionId = getActiveSession()?.session_id;

  return runRecognition(async () => {
    try {
      await verifyActiveSession();
      if (
        !DEMO_MODE &&
        getActiveSession()?.session_id !== sessionId
      ) {
        throw new Error(
          "目前 Session 已變更，請重新開始辨識。"
        );
      }

      setRecognitionLoading(true, "正在錄影，請保持手勢...");
      const video = await captureCameraVideo();
      if (getActiveSession()?.session_id !== sessionId) {
        throw new Error("錄影期間 Session 已變更，請重新錄製。");
      }
      return await submitVideo(video, sessionId);
    } catch (error) {
      if (!sessionId || getActiveSession()?.session_id === sessionId) {
        resultText.innerText = error.message || "無法擷取影片進行辨識。";
      }
      throw error;
    }
  });
}

export function initRecognition() {
  const button = document.getElementById("recognize_btn");
  document
    .getElementById("calibrate_emotion_btn")
    ?.addEventListener("click", beginPersonalEmotionCalibration);
  button?.addEventListener("click", () => {
    recognizeFromCamera().catch((error) => {
      console.error("手語辨識失敗:", error);
    });
  });
  startEmotionFrameAnalysis();
}
