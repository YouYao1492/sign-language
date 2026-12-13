import { apiRequest } from "./apiClient.js";

export function analyzeEmotionFrame(frame, sessionId) {
  if (typeof frame !== "string") {
    throw new TypeError("情緒分析需要圖片影格。");
  }
  if (!sessionId?.trim()) {
    throw new Error("情緒分析請求需要 session_id。");
  }

  const match = frame.match(/^data:image\/jpeg;base64,(.+)$/);
  if (!match) {
    throw new Error("情緒分析影格必須是 JPEG 圖片。");
  }

  const bytes = Uint8Array.from(atob(match[1]), (character) =>
    character.charCodeAt(0),
  );
  const formData = new FormData();
  formData.append("frame", new Blob([bytes], { type: "image/jpeg" }), "frame.jpg");
  formData.append("session_id", sessionId);

  return apiRequest("/api/emotion/frame", {
    method: "POST",
    body: formData,
  });
}

export function startPersonalEmotionCalibration(sessionId) {
  if (!sessionId?.trim()) {
    throw new Error("個人化校正請求需要 session_id。");
  }

  const formData = new FormData();
  formData.append("session_id", sessionId);

  return apiRequest("/api/emotion/calibration/start", {
    method: "POST",
    body: formData,
  });
}
