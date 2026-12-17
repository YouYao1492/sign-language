# SignBridge AI 對話匯出

匯出時間：2026-12-11

## 1. 臉部表情與文法表情的疊加

### 使用者

如果臉部表情與文法表情的「疊加」，負責掌管句型結構，該如何做?

### AI 助手

可以這樣設計，重點是「句型規劃器負責時間與優先順序，動畫層負責把表情疊加」。

目前 `frontend/js/features/avatar.js` 的 `updateAvatarEmotion()` 直接修改嘴巴、眼睛和眉毛；`frontend/js/features/recognition.js` 又每 500ms 更新一次情緒，因此很容易覆蓋文法表情。

建議架構：

```text
文字 / 語音
   ↓
句型規劃器
   ├─ 手勢序列
   ├─ 文法表情時間軸
   └─ 情緒表情
   ↓
表情合成器
   ↓
虛擬人物動畫
```

#### 1. 分開兩種表情

```js
const faceState = {
  affective: {
    emotion: "HAPPY",
    intensity: 0.7,
  },
  grammar: {
    type: "QUESTION",
    intensity: 1,
    start: 0,
    end: 1800,
  },
};
```

- **臉部情緒**：高興、難過、生氣、驚訝。
- **文法表情**：疑問句、否定句、條件句、主題化。
- 文法表情應有 `start`、`end` 和優先順序。

#### 2. 由句型規劃器產生時間軸

例如：

```json
{
  "text": "你要去醫院嗎",
  "signs": ["你", "要", "去", "醫院"],
  "grammar": [
    {
      "type": "QUESTION",
      "start": 800,
      "end": 2600,
      "facial": {
        "brow": "RAISE",
        "head": "TILT_UP"
      }
    }
  ],
  "emotion": {
    "type": "NEUTRAL",
    "intensity": 0.2
  }
}
```

這代表整句手勢播放時，從 0.8 秒到 2.6 秒使用疑問句眉毛與抬頭。

#### 3. 表情合成器處理疊加

不要讓情緒直接覆蓋整張臉，而是分區域組合：

```text
眉毛：文法表情優先
眼睛：文法表情或情緒
嘴巴：情緒優先，文法表情可局部修改
頭部：文法表情優先
```

例如疑問句＋高興：

```text
眉毛：上揚
眼睛：微瞇
嘴巴：微笑
頭部：略微抬起
```

#### 4. 建議修改現有程式

在 `frontend/js/features/avatar.js` 中拆成：

```js
applyAffectiveExpression(emotion);
applyGrammarExpression(grammar);
composeFaceExpression({ affective, grammar });
```

不要在 `frontend/js/features/recognition.js` 的每個影格直接呼叫 `updateAvatarEmotion()`，應改成：

```js
setAffectiveExpression(emotionData.emotion1, emotionData.score1);
```

再由句型規劃器在指定時間呼叫：

```js
setGrammarExpression({
  type: "QUESTION",
  start: 800,
  end: 2600,
});
```

最後由一個動畫迴圈合成：

```js
renderFaceExpression();
```

#### 最重要的原則

- **句型結構負責「何時出現、持續多久、優先權」**。
- **情緒辨識只提供情緒強度**。
- **文法表情不應被情緒覆蓋**。
- **手勢、文法表情、情緒要使用同一條時間軸**。

最適合負責疊加的是「句型規劃器＋表情合成器」，不是單獨的情緒辨識模組。

## 2. 在詞語後方加入情緒

### 使用者

並且我最後要顯示在詞語後方加入情緒，例如：你吃飽了嗎?(疑惑)

### AI 助手

目前後端情緒類別是 `HAPPY / SAD / SURPRISE / TENSE / CALM`，沒有「疑惑」這個類別；因此「疑惑」應視為句型標註，而不是把它假裝成模型偵測結果。

文字結果會在句尾加上括號標註：

```text
你吃飽了嗎？（疑惑）
```

目前已在 `frontend/js/features/recognition.js` 加入以下邏輯：

```js
const EMOTION_LABELS = Object.freeze({
  HAPPY: "開心",
  SAD: "難過",
  SURPRISE: "驚訝",
  TENSE: "緊張",
  CALM: "平靜",
  UNCERTAIN: "不確定",
});

function formatRecognizedText(text, emotionData) {
  const isQuestion = /[？?]$/.test(text) || /(?:嗎|呢|呀)$/.test(text);
  const emotionLabel =
    (isQuestion ? "疑惑" : EMOTION_LABELS[emotionData?.emotion1]) || null;

  if (!emotionLabel) return text;

  return `${text}（${emotionLabel}）`;
}
```

辨識完成後：

```js
const recognizedText = formatRecognizedText(responseText.trim(), emotionData);
```

這會讓即時辨識結果與對話紀錄使用相同文字。

支援標註：

- 開心
- 難過
- 驚訝
- 緊張
- 平靜
- 不確定

語法檢查因工具權限被拒，未執行。

## 3. 是否需要與後端結合

### 使用者

目前只要告訴我，如何做?是否跟後端要結合之類的

### AI 助手

是的，若要正式使用，建議與後端結合；目前的做法是前端暫時判斷，適合展示，但不適合正式辨識。

### 建議做法

1. **後端負責句型分析**
   - 判斷疑問句、否定句、條件句、強調句。
   - 判斷句尾情緒或文法表情。
   - 回傳可供動畫使用的時間軸。

2. **前端負責顯示與動畫**
   - 顯示 `你吃飽了嗎？（疑惑）`。
   - 在對應時間播放眉毛上揚、頭部微抬等動畫。
   - 疊加臉部情緒，例如開心或難過。

### 建議 API 回傳格式

```json
{
  "text": "你吃飽了嗎?",
  "grammar": {
    "type": "QUESTION",
    "emotion": "CONFUSED",
    "label": "疑惑",
    "start_ms": 800,
    "end_ms": 2600
  },
  "affective_emotion": {
    "type": "HAPPY",
    "score": 82
  }
}
```

目前專案的 `/api/recognize` 只回傳：

```json
{
  "text": "...",
  "emotion": {
    "emotion1": "HAPPY"
  }
}
```

因此目前前端是用問號或「嗎／呢／呀」判斷疑問句。這種方式可以先展示，但後端應新增 `grammar` 欄位，才能正確處理：

- 「你吃飽了嗎？」→ 疑惑
- 「你沒有吃？」→ 疑惑／否定
- 「如果你餓，就去吃」→ 條件句
- 「我真的很高興！」→ 強調

最好的分工：

- **後端：理解句型、產生文法表情資料**
- **前端：顯示文字標註、播放動畫、疊加情緒**

## 4. AI Model 是否需要修改

### 使用者

ai_model要做什麼嗎

### AI 助手

有，需要修改 `ai_model`，但不一定要重新訓練手語模型。

目前 `ai_model/main.py` 的 `/api/recognize` 只回傳：

```json
{
  "text": "你吃飽了嗎?",
  "emotion": {
    "emotion1": "HAPPY"
  }
}
```

建議 `ai_model` 新增「句型／文法表情分析」流程：

```python
def analyze_grammar(text):
    if text.endswith(("嗎", "呢", "吧")) or text.endswith("?"):
        return {
            "type": "QUESTION",
            "emotion": "CONFUSED",
            "label": "疑惑",
            "start_ms": 800,
            "end_ms": 2600,
        }

    return {
        "type": "STATEMENT",
        "emotion": None,
        "label": None,
        "start_ms": 0,
        "end_ms": 0,
    }
```

然後 `/api/recognize` 回傳：

```json
{
  "text": "你吃飽了嗎?",
  "grammar": {
    "type": "QUESTION",
    "emotion": "CONFUSED",
    "label": "疑惑",
    "start_ms": 800,
    "end_ms": 2600
  },
  "emotion": {
    "emotion1": "HAPPY",
    "score1": 82
  }
}
```

### AI Model 要做的事情

1. 保留現有手語辨識。
2. 新增句型分析。
3. 判斷疑問句、否定句、條件句、強調句。
4. 產生文法表情種類與時間軸。
5. 保留臉部情緒辨識。
6. 在 `main.py` 的辨識結果加入 `grammar`。

### 不需要立即做的事情

- 不需要重新訓練手語辨識模型。
- 不需要把「疑惑」加入情緒分類模型。
- 不需要讓模型直接生成 SVG 或動畫。

最適合的分工：

```text
手語模型：辨識手勢 → 文字
句型分析：文字 → 文法類型、疑惑標註、時間軸
情緒模型：臉部影像 → 開心／難過／驚訝等
前端：顯示文字並合成動畫
```

## 5. 前端、AI Model 與後端的分工

### 使用者

我是負責前端跟ai_model，後端是其他人負責，該如何分工

### AI 助手

可以依「模型服務」與「應用後端」分工，避免三方重複實作。

| 負責人       | 工作內容                                                               |
| ------------ | ---------------------------------------------------------------------- |
| 你：AI Model | 手勢辨識、臉部情緒辨識、句型／文法表情分析，提供 AI 服務 API           |
| 你：前端     | 顯示辨識文字、標註情緒、播放手勢動畫、疊加臉部表情                     |
| 後端         | 接收前端請求、呼叫 AI 服務、儲存 Session／歷史紀錄、統一錯誤與回傳格式 |

### AI Model 的責任

目前 `ai_model/main.py` 可保留為 AI 服務入口，但不負責：

- 使用者登入
- Session 管理
- 資料庫
- 歷史對話儲存

AI Model 應提供：

```json
{
  "text": "你吃飽了嗎?",
  "grammar": {
    "type": "QUESTION",
    "emotion": "CONFUSED",
    "label": "疑惑",
    "start_ms": 800,
    "end_ms": 2600
  },
  "emotion": {
    "emotion1": "HAPPY",
    "score1": 82
  }
}
```

### 後端的責任

後端呼叫 AI Model：

```text
前端
  → 後端 /api/recognize
  → AI Model /internal/recognize
  → 後端整理結果
  → 前端
```

後端負責將結果存入對話紀錄，但不應自行判斷「疑惑」或重做 AI 模型推論。

### 前端的責任

前端只處理已整理好的資料：

```js
const displayText = `${response.data.text}（${response.data.grammar.label}）`;
```

前端依據：

```js
response.data.grammar.start_ms;
response.data.grammar.end_ms;
```

控制文法表情的開始與結束；依據：

```js
response.data.emotion.emotion1;
```

控制臉部情緒。

### 必須先確認的 API 契約

```json
{
  "text": "string",
  "grammar": {
    "type": "QUESTION | STATEMENT | NEGATION | CONDITION",
    "emotion": "CONFUSED | null",
    "label": "疑惑 | null",
    "start_ms": 0,
    "end_ms": 0
  },
  "emotion": {
    "emotion1": "HAPPY | SAD | SURPRISE | TENSE | CALM",
    "score1": 0
  }
}
```

### 建議開發順序

1. AI Model 先完成 `grammar` 欄位。
2. 後端接入 AI Model，並固定回傳格式。
3. 前端依照固定格式顯示 `（疑惑）`。
4. 前端再加入文法表情時間軸與動畫。
5. 最後串接歷史紀錄與 Session。

## 6. 製作順序

### 使用者

所以製作順序是先ai_model完成，再後端，最後前端嗎

### AI 助手

可以，但更好的順序是先約定介面，再並行開發，最後整合。

```text
1. 先定義 API 契約
2. AI Model 開發並驗證
3. 後端串接 AI Model
4. 前端依契約完成顯示與動畫
5. 三方整合測試
```

### 1. 先定義 API 契約

在任何人開始實作前，先確認：

```json
{
  "text": "你吃飽了嗎?",
  "grammar": {
    "type": "QUESTION",
    "emotion": "CONFUSED",
    "label": "疑惑",
    "start_ms": 800,
    "end_ms": 2600
  },
  "emotion": {
    "emotion1": "HAPPY",
    "score1": 82
  }
}
```

此契約應包含：

- 欄位名稱
- 欄位型別
- 可接受值
- 缺少資料時的處理方式
- 錯誤格式

### 2. AI Model 先完成核心輸出

AI Model 需要驗證：

- 手勢辨識仍能回傳 `text`
- 情緒辨識仍能回傳 `emotion`
- 新增 `grammar`
- API 可獨立測試

可先用固定測試資料驗證：

```json
{
  "text": "你吃飽了嗎?",
  "grammar": {
    "type": "QUESTION",
    "emotion": "CONFUSED",
    "label": "疑惑"
  }
}
```

### 3. 後端再串接

後端負責：

- 呼叫 AI Model
- 驗證 AI 回傳
- 轉換成前端需要的格式
- 儲存 Session 與歷史紀錄
- 對外提供 `/api/recognize`

後端不需要重做句型分析。

### 4. 前端最後接入

前端負責：

- 顯示 `你吃飽了嗎？（疑惑）`
- 播放文法表情
- 疊加臉部情緒
- 顯示錯誤狀態
- 儲存或載入歷史訊息

### 建議的實際開發順序

```text
API 契約
  ↓
AI Model 開發與單元測試
  ↓
後端串接與 Mock/整合測試
  ↓
前端接入與 UI 測試
  ↓
三方端對端測試
```

### 若要節省時間

可以讓前端先用 Mock API 開發：

```js
const mockResponse = {
  text: "你吃飽了嗎?",
  grammar: {
    type: "QUESTION",
    emotion: "CONFUSED",
    label: "疑惑",
    start_ms: 800,
    end_ms: 2600,
  },
  emotion: {
    emotion1: "HAPPY",
    score1: 82,
  },
};
```

這樣前端不必等 AI Model 或後端完成，但正式環節仍應由 AI Model 產生 `grammar`，後端負責轉送。

結論：**不是完全依序做，而是先定契約，再由 AI Model、後端、前端並行開發，最後整合；AI Model 是最先需要完成核心模型輸出的部分。**

## 7. 目前已修改的程式

修改位置：

- `frontend/js/features/recognition.js`

主要新增：

- `EMOTION_LABELS`
- `formatRecognizedText()`
- 將辨識文字格式化後再顯示與加入對話紀錄

## 8. 建議的最終資料流

```text
手語影片
  ↓
AI Model：手勢辨識
  ↓
AI Model：句型／文法分析
  ↓
AI Model：臉部情緒辨識
  ↓
後端：驗證、儲存、統一回傳
  ↓
前端：顯示文字與情緒標註
  ↓
前端：播放手勢與表情動畫
```

• 手勢／影片辨識。
• 表情特徵、基準校正、個人化校正。
• HAPPY、SAD、SURPRISE、TENSE、CONFUSED、CALM 分數。
• 指數平滑及模式切換重設。
• 情緒影格 API 與影片情緒 API。
frontend 已完成
• 攝影機、錄影、辨識、情緒面板、虛擬人、會員、Session、聊天。
• 情緒資料已可顯示。
• 已將情緒面板移至左側辨識區上方。
後端仍需完成
• 提供 /api/emotion/frame 與 /api/emotion/calibration/start，目前只有 AI 模型端有這些路由。
• POST /api/recognize 回傳的情緒資料目前被 ai_client 捨棄，只回傳 text。
• 後端需透傳 AI 回傳的 emotion，並儲存或回傳給前端。
• 確認正式環境的 AI／後端 URL 與連接埠，避免前端目前指向 127.0.0.1:8000 但兩個服務共用同一埠。
• 補上後端情緒 API、AI 回傳格式與錯誤處理測試
