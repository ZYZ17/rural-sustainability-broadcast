# 鄉村永續廣播

以臺中市東勢區為主的農產品行情與氣象廣播網頁。可選擇作物與市場、調整播報項目、比較氣候基準，並使用 VoxHakka **大埔腔**合成廣播語音。

## 線上展示

<https://zyz17.github.io/rural-sustainability-broadcast/>

網站有兩種運行方式：

- **即時模式**：透過 **Tailscale Funnel** 連到本機後端，可即時抓取資料並合成大埔腔語音。固定 API 網址為 `https://zyz.taild8c73f.ts.net`。
- **離線模式**：GitHub Pages 使用每日更新的 `data/snapshot.json`，依使用者勾選的作物／市場在瀏覽器組稿，再用預錄語音素材包播放，不需要後端。

需保持本機後端與 Tailscale Funnel 開啟；後端失效時，網站會自動退回離線快照，不會停在空白畫面。強制切換可用 `?mode=live` 或 `?mode=static`。若要重新啟動 Funnel：

```powershell
tailscale funnel --bg 8000
```

若 Funnel 網址改變，重新部署網站：

```powershell
./scripts/deploy_pages_branch.ps1 -ApiBase "https://新網址"
```

## 功能

- 作物／市場多重選擇，設定會記憶於瀏覽器本機
- 播報項目全選／全取消（上價、中價、下價、平均價、交易量、漲跌）
- 氣溫與雨量依比較基準同步切換（近 30 年／近 10 年／近 5 年／去年）
- 11 個客家人節慶祝語，依農曆自動插入，生肖使用新年生肖
- 設定內「點選發音」滑軌：先預錄 39 個作物與市場名稱，點選即播放大埔腔；取消選取不發音

## 本機啟動

需要 Python 3.11+。

```powershell
cd backend
pip install -r requirements.txt
cp .env.example .env
# 在 .env 填入你的 CWA_API_KEY
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

開啟 <http://127.0.0.1:8000/>。後端同時提供前端靜態檔案與 API，不需另外啟動 Vite。

`.env` 含 API 金鑰，已加入 `.gitignore`，不會上傳。

## 專案結構

- `backend/app/`：FastAPI 後端、氣象／行情／氣候提供者、廣播稿與 TTS 服務
- `frontend/`：單頁前端（`src/main.js`、`src/style.css`、`public/crops/`）
- `data/`：作物、市場、節慶祝語、客語詞彙等設定；TTS 快取不進版本控制
- `scripts/`：抓取與產生資料的小工具
- `docs/tts.md`：語音合成說明
- `docs/voicepack.md`：離線快照、預錄語音素材包與每日更新

## 離線快照更新

```powershell
python -X utf8 scripts/fetch_prices.py
python -X utf8 scripts/fetch_weather.py   # 需要 CWA_API_KEY
python -X utf8 scripts/build_static_data.py
node scripts/check_static_compose.mjs
```

GitHub Actions 會每天自動執行上述流程並發佈到 `gh-pages`；設定方式見 `docs/voicepack.md`。

## 語音

語音由 [VoxHakka](https://huggingface.co/spaces/united-link/taiwanese-hakka-tts) 提供，設定為大埔腔、 speaker `宋涵葳`。首次合成較慢，之後會快取於 `data/tts_samples/`。

等待合成時會播放大埔腔童謠〈月光光、吊四方〉，音檔來自 [臺中市政府客家事務委員會](https://www.hakka.taichung.gov.tw/71507/Lpsimplelist)，依該會「政府網站資料開放宣告」使用並註明出處。播放時會先漸強，合成完成後 5 秒漸弱，語音播完後音樂從中斷處漸強續播。

### 預錄語音素材包與離線模式

`feat/voice-pack` 分支把「固定詞句預錄＋瀏覽器拼接數字」變成離線模式的預設播放方式，讓行情廣播不必即時呼叫模型，也不必保持後端開啟。離線模式用 `?mode=static`，即時模式用 `?mode=live`；`?voicepack=1/0` 仍可單獨控制素材包。產生方式、每日排程、覆蓋規則與回退步驟見 `docs/voicepack.md`。
