# 預錄語音素材包（實驗分支）

> 狀態：`feat/voice-pack` 技術嘗試，預設關閉。未開啟時，網站行為與原本版本完全相同。

這個分支要驗證一件事：**廣播播放時不必呼叫 TTS 模型，也不必保持本機後端開著**。做法是把固定詞句、作物／市場名稱與數字片段預先合成成短音檔，瀏覽器再用 Web Audio 依廣播稿順序拼接播放。

## 與原本流程的差異

| 項目 | 原本 | 素材包模式 |
|---|---|---|
| 播放行情 | 呼叫 `/api/tts/jobs`，等待 VoxHakka 合成 | 讀取 `frontend/public/voice/clips/` 的音檔 |
| 需要後端 | 需要 | 不需要 |
| 需要網路 | 需要連到 Space | 只需要靜態網站 |
| 每日價格 | 每次重新合成 | 由數字片段即時拼接 |
| 缺件時 | 無 | 整段退回原本的即時合成 |

## 開啟方式

素材包預設關閉，避免影響現有版本。可用下列任一方式開啟：

- 網址加上 `?voicepack=1`
- 在瀏覽器主控台設定 `localStorage.setItem('voicepack', '1')` 後重新整理
- 關閉：`?voicepack=0` 或 `localStorage.removeItem('voicepack')`

若要同時測試「完全靜態」模式，使用：

```text
?static&voicepack=1
```

## 組成

- `frontend/public/voice/manifest.json`：文字、音檔路徑、長度、分類與授權資訊
- `frontend/public/voice/clips/*.wav`：實際音檔（實驗分支直接提交，讓 Pages 可獨立播放）
- `scripts/build_voice_pack.py`：掃描作物、市場、節慶、廣播範本與數字，產生缺少的片段
- `scripts/compress_voice_pack.py`：降到 16 kHz 並修掉每段音檔前後多餘的靜音
- `scripts/check_voice_pack.mjs`：用靜態廣播檢查素材覆蓋率、播放長度與實際下載量
- `frontend/src/voicepack.js`：文字比對、停頓計算與 Web Audio 播放器

目前素材包含：

- 開場、結尾、行情用語、天氣用語、節氣、星期與單位
- 18 種作物的華語／客語名稱
- 21 個市場名稱與 API 別名
- 節慶祝語與十二生肖
- 0–9、十、百、千、萬、小數點、負數與百分比片段

## 產生與重建

先確認已安裝 `backend/requirements.txt`，並可連到公開的 VoxHakka Space。

```powershell
# 只列出目前還缺哪些片段，不合成
python -X utf8 scripts/build_voice_pack.py --dry-run

# 先產生核心詞句、名稱與數字（名稱會優先命中 data/tts_samples 快取）
python -X utf8 scripts/build_voice_pack.py --categories core,names,numbers

# 補齊天氣與節慶
python -X utf8 scripts/build_voice_pack.py --categories weather,festivals

# 只補靜態展示廣播還缺的片段
python -X utf8 scripts/build_voice_pack.py --from-broadcast frontend/public/data/broadcast.json

# 檢查清單是否完整
python -X utf8 scripts/build_voice_pack.py --check

# 降到 16 kHz 並修剪前後靜音，讓素材包維持在較小體積
python -X utf8 scripts/compress_voice_pack.py

# 用靜態展示廣播檢查覆蓋率、播放長度與實際下載量
node scripts/check_voice_pack.mjs
```

產生器沿用 `data/tts_samples/` 的 hash 快取，中斷後可重新執行續跑；每 10 個片段會更新一次 manifest。若 Space 忙碌，腳本會依既有機制重試。第一次全量產生約需一小時，建議先用 `--limit` 或 `--categories` 小規模確認音質。

目前完整素材為 330 段、9.6 MB；靜態展示廣播用到 58 段、約 1.3 MB。引擎無法轉音的字（例如「卅」「闔」「遂」）會記錄在 manifest 的 `skipped`，不會中斷產生流程。

`compress_voice_pack.py` 預設保留開頭 15 ms、結尾 50 ms 的靜音，避免切掉尾音；已處理過的素材會記在 manifest 的 `trimmed`，重跑時不會再修一次（必要時加 `--force-trim`）。

## 播放規則

1. 後端在每個廣播段落加上 `tts_text`，前端不需要再自行換算阿拉伯數字。
2. 前端以「最長優先」比對 manifest 裡的詞句。
3. 詞間停頓 0 ms、逗號 350 ms、句號 700 ms、段落間 1,000 ms。
4. 只有覆蓋率達 90% 且沒有缺件時才使用素材包；否則整段回到 `/api/tts/jobs`。
5. 播放、暫停、繼續與重播都沿用原本的按鈕。

## 驗收方式

- 開啟 `?voicepack=1`，播放廣播後確認瀏覽器網路面板沒有 `/api/tts/jobs` 請求。
- 關掉後端與網路，使用 `?static&voicepack=1`，確認已載入的靜態展示仍可播放。
- 比對素材包版本與即時合成版本的段落順序、數字與停頓。
- 確認 `voice/` 目錄大小在 15 MB 以內。

## 回退

這個分支不影響 `main`。若效果不理想：

```powershell
git switch main
git branch -D feat/voice-pack
```

或保留分支但維持預設關閉；沒有 `?voicepack=1` 時不會載入 manifest，也不會改變原本播放流程。

## 限制

- 音檔仍來自 VoxHakka，授權為 `CC BY-NC 4.0`，僅供非商業使用，需保留出處。
- 拼接的停頓與語調仍需母語者試聽調整。
- 新增作物、市場或節慶時，要重新執行產生器。
- 天氣自由文句的變動較大；若素材包沒有對應片段，會整段退回即時合成。
- 素材包是靜態檔案，資料更新後不會自動重建；需手動或由 GitHub Actions 排程重建。
