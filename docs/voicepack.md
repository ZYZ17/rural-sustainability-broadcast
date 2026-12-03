# 預錄語音素材包與離線快照模式

> 狀態：`feat/voice-pack` 技術嘗試。線上 `main` 尚未變更；部署後 GitHub Pages 會自動使用「離線快照＋預錄語音」，本機後端則維持即時模式。

這個分支要驗證一件事：**廣播播放時不必呼叫 TTS 模型，也不必保持後端開著**。做法是把固定詞句、作物／市場名稱與數字片段預先合成成短音檔，瀏覽器再用 Web Audio 依廣播稿順序拼接播放；廣播稿本身由瀏覽器依使用者勾選的作物／市場，用預先算好的快照即時組出來。

## 三種運行狀態

| 狀態 | 判斷方式 | 資料 | 語音 |
|---|---|---|---|
| 即時（live） | 有 `api_base`、本機後端，或 `?mode=live` | `/api/bootstrap`、`/api/broadcast` | `/api/tts/jobs` 即時合成 |
| 離線快照（snapshot） | GitHub Pages、`?mode=static`、`?static` | `data/snapshot.json` | 預錄素材包（預設開啟） |
| 自動降級 | live 的 bootstrap／broadcast 失敗 | 改讀 `data/bootstrap.json`、`data/snapshot.json` | 預錄素材包 |

`?mode=` 優先權最高；沒有指定時，有 API 網址就走 live，否則靜態網站走 snapshot。舊的 `?static` 仍等於 `?mode=static`。降級後會清除 API 網址並顯示「無法連線到即時 API，已改用離線快照」，不會停在空白畫面。

## 離線快照

`frontend/public/data/snapshot.json` 在建置時產生，內容包含：

- `trade_date`／`trade_date_text`：行情日期與已轉好的中文日期
- `templates`：廣播範本
- `crops`：作物華語／客語名稱
- `weather`：天氣摘要與警報
- `calendar`：建置日前後各 120 天的農曆、節氣、節慶（讓快照放久一點仍能正確開場）
- `rows`：每筆行情的上價、中價、下價、平均價、交易量、漲跌，都已轉成中文，瀏覽器不必再實作數字規則

前端 `frontend/src/compose.js` 的 `composeBroadcast()` 完全對齊 `backend/app/services/broadcast.py`：段落順序是開場→節慶→行情日期→氣象→行情→結尾，行情依「選擇的作物順序、再依市場代碼」排序。`frontend/src/speech.js` 則和 `backend/app/services/textnorm.py` 共用同一套數字、百分比、日期規則。

### 產生快照

```powershell
# 需要 data/snapshots/prices_latest.json（先跑過後端或 scripts/fetch_prices.py）
python -X utf8 scripts/build_static_data.py

# 只檢查大小、不寫檔
python -X utf8 scripts/build_static_data.py --dry-run

# 指定日期，方便比對
python -X utf8 scripts/build_static_data.py --today 2026-12-03
```

會同時更新 `frontend/public/data/bootstrap.json`，讓靜態網站的作物、市場、氣象與氣候和後端一致。若當次沒有新的氣象或氣候快照，會沿用舊 `bootstrap.json` 的區塊，不會把畫面清空。

### 每日自動更新

`.github/workflows/update-snapshot.yml` 每天 06:17（台北時間）抓行情、氣象，重建快照、跑組稿比對，再強制推送 `gh-pages`。需要設定：

- Repository secret `CWA_API_KEY`（中央氣象署金鑰）
- Pages 來源為 `gh-pages` 分支
- repo 為 public，Actions 與 Pages 才不會計費；公開 repo 的排程若連續 60 天沒有活動會被停用，可手動 `workflow_dispatch` 喚醒

行情開放資料不需要金鑰；氣象抓取失敗時會沿用舊快照的天氣，其餘步驟照常發佈。

## 與原本流程的差異

| 項目 | 原本 | 素材包模式 |
|---|---|---|
| 播放行情 | 呼叫 `/api/tts/jobs`，等待 VoxHakka 合成 | 讀取 `frontend/public/voice/clips/` 的音檔 |
| 需要後端 | 需要 | 不需要 |
| 需要網路 | 需要連到 Space | 只需要靜態網站 |
| 每日價格 | 每次重新合成 | 由快照文字與數字片段即時拼接 |
| 缺件時 | 無 | 整段退回原本的即時合成（live）或預錄展示稿（snapshot） |

## 開啟方式

- 離線快照：`?mode=static`
- 強制即時：`?mode=live`
- 舊寫法：`?static` 等於 `?mode=static`
- 關閉素材包：`?voicepack=0`
- 強制開啟素材包：`?voicepack=1`
- 也可用 `localStorage.setItem('voicepack', '1')` 記住偏好

在 snapshot 模式，素材包預設開啟；live 模式維持預設關閉。

## 組成

- `frontend/public/voice/manifest.json`：文字、音檔路徑、長度、分類與授權資訊
- `frontend/public/voice/clips/*.wav`：實際音檔（直接提交，讓 Pages 可獨立播放）
- `frontend/public/data/snapshot.json`：離線廣播所需的預算資料
- `scripts/build_static_data.py`：產生 `snapshot.json` 與 `bootstrap.json`
- `scripts/build_voice_pack.py`：掃描作物、市場、節慶、廣播範本與數字，產生缺少的片段
- `scripts/compress_voice_pack.py`：降到 16 kHz 並修掉每段音檔前後多餘的靜音
- `scripts/check_voice_pack.mjs`：用靜態廣播檢查素材覆蓋率、播放長度與實際下載量
- `scripts/check_static_compose.mjs`：比對瀏覽器與後端組稿是否逐字相同，並檢查 378 種作物／市場組合的覆蓋率
- `frontend/src/compose.js`：瀏覽器組稿
- `frontend/src/speech.js`：數字、百分比、日期等共用語音文字規則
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

# 比對離線組稿與後端，並檢查所有作物／市場組合
node scripts/check_static_compose.mjs
```

產生器沿用 `data/tts_samples/` 的 hash 快取，中斷後可重新執行續跑；每 10 個片段會更新一次 manifest。若 Space 忙碌，腳本會依既有機制重試。第一次全量產生約需一小時，建議先用 `--limit` 或 `--categories` 小規模確認音質。

目前完整素材為 330 段、9.6 MB；靜態展示廣播用到 58 段、約 1.3 MB。引擎無法轉音的字（例如「卅」「闔」「遂」）會記錄在 manifest 的 `skipped`，不會中斷產生流程。

`compress_voice_pack.py` 預設保留開頭 15 ms、結尾 50 ms 的靜音，避免切掉尾音；已處理過的素材會記在 manifest 的 `trimmed`，重跑時不會再修一次（必要時加 `--force-trim`）。

## 播放規則

1. 後端或離線快照都會在每個廣播段落提供 `tts_text`，前端不需要再自行換算阿拉伯數字。
2. 前端以「最長優先」比對 manifest 裡的詞句。
3. 詞間停頓 0 ms、逗號 350 ms、句號 700 ms、段落間 1,000 ms。
4. 只有覆蓋率達 90% 且沒有缺件時才使用素材包。
5. live 模式缺件時整段回到 `/api/tts/jobs`；snapshot 模式缺件時退回 `data/broadcast.json` 的預錄展示稿。
6. 播放、暫停、繼續與重播都沿用原本的按鈕。

## 驗收方式

- 開啟 `?mode=static`，選不同作物／市場後按播放，確認稿子內容與選擇一致，且網路面板沒有 `/api/broadcast`、`/api/tts/jobs` 請求。
- 完全斷網後重新整理 `?mode=static&voicepack=1`，確認仍能載入快照並播放。
- 開啟 `?mode=live` 後關掉後端，確認會自動顯示降級訊息並改用離線快照。
- 比對素材包版本與即時合成版本的段落順序、數字與停頓。
- 確認 `voice/` 目錄大小在 15 MB 以內。

## 回退

若實驗失敗，直接切回 `main`：

```powershell
git switch main
git branch -D feat/voice-pack
```

若已部署到 Pages，重新以 `main` 或原本的 `deploy_pages_branch.ps1` 覆蓋 `gh-pages` 即可。

## 限制

- 音檔仍來自 VoxHakka，授權為 `CC BY-NC 4.0`，僅供非商業使用，需保留出處。
- 拼接的停頓與語調仍需母語者試聽調整。
- 新增作物、市場或節慶時，要重新執行產生器。
- 天氣自由文句的變動較大；若素材包沒有對應片段，live 會退回即時合成，snapshot 會退回預錄展示稿。
- 快照由每日排程更新；排程失敗時網站仍可播放上一次成功的快照，但行情日期會停留在舊資料。
