# 客語多腔調 TTS（VoxHakka）

本專案的廣播語音使用 VoxHakka 的 Hugging Face Space 合成，不再使用瀏覽器內建的華語 `speechSynthesis`。

## 引擎與授權

- Space：`united-link/taiwanese-hakka-tts`
- 模型：`formospeech/yourtts-htia-240704`
- 腔調：由模型直接列出，共 6 種
  - `sixian`（四縣）
  - `hailu`（海陸）
  - `dapu`（大埔）
  - `raoping`（饒平）
  - `zhaoan`（詔安）
  - `nansixian`（南四縣）
- 語者：由模型直接列出，共 18 位；預設延用 `宋涵葳`（東勢）
- 授權：`CC BY-NC 4.0`，僅供非商業使用
- 出處標註依目前腔調與語者動態產生，例如 `VoxHakka／FormoSpeech yourtts-htia-240704（宋涵葳，大埔）`
- 論文：[VoxHakka: A Dialectally Diverse Multi-speaker Text-to-Speech System for Taiwanese Hakka](https://arxiv.org/abs/2409.01548)（arXiv:2409.01548）

### 引用（Citation）

依 [formospeech/yourtts-htia-240704](https://huggingface.co/formospeech/yourtts-htia-240704) Model Card 之 Citation 區段，使用本模型請引用：

```bibtex
@article{chen2024voxhakka,
  title={VoxHakka: A Dialectally Diverse Multi-speaker Text-to-Speech System for Taiwanese Hakka},
  author={Chen, Li-Wei and Lee, Hung-Shin and Chang, Chen-Chi},
  journal={arXiv preprint arXiv:2409.01548},
  year={2024}
}
```

完整的模型清單存放於 `data/voices.json`，由 `scripts/update_static_data.py` 在 09:00 向模型同步，前端可透過 `GET /api/voices` 取得。使用者在「設定」視窗與作物、市場一起選擇腔調與語者，儲存後會記在 `GET/POST /api/preferences` 與瀏覽器 `localStorage`，之後播放廣播都沿用該設定。

### 腔調與語者的對應

模型的 6 腔調 × 18 語者為平面組合，但官方 Space 示範呈現明顯的對應。前端採「官方示範＋同地區擴充」限縮語者下拉，並顯示性別與地區：

| 腔調 | 官方示範（預設、標推薦） | 可選語者數（男／女） | 擴充地區 |
| --- | --- | --- | --- |
| 四縣 `sixian` | 戴君儒、江芮敏 | 10（3／7） | 苗栗、桃園＋新竹示範 |
| 海陸 `hailu` | 戴君儒 | 7（4／3） | 新竹 |
| 大埔 `dapu` | 宋涵葳 | 1（0／1） | 東勢 |
| 饒平 `raoping` | 江芮敏 | 8（2／6） | 苗栗 |
| 詔安 `zhaoan` | 洪藝晅 | 1（0／1） | 雲林 |
| 南四縣 `nansixian` | 江芮敏 | 8（2／6） | 苗栗 |

切換腔調時，若目前語者不屬於新腔調的可選清單，會自動改為該腔調的官方示範語者；後端 `resolve_voice()` 與偏好設定也會做同樣的校正。

## 設定

在 `backend/.env` 可覆寫以下變數（範例見 `backend/.env.example`）：

```dotenv
TTS_ENGINE=voxhakka_space
TTS_SPACE=united-link/taiwanese-hakka-tts
TTS_MODEL=yourtts-htia-240704
TTS_DIALECT=dapu
TTS_SPEAKER=宋涵葳
TTS_SPEED=1.15
TTS_TIMEOUT_SECONDS=900
TTS_CACHE_ENABLED=1
```

## API

### 建立合成工作

```http
POST /api/tts/jobs
Content-Type: application/json

{"text": "今晡日東勢市場，甜柿平均價一百零四元。", "dialect": "sixian", "speaker": "宋涵葳"}
```

`dialect` 與 `speaker` 可省略，省略時使用 `data/voices.json` 的預設值。

回應：

```json
{
  "id": "a1b2c3d4e5f6",
  "status": "queued",
  "dialect": "sixian",
  "dialect_label": "四縣",
  "speaker": "宋涵葳",
  "audio_url": null,
  "attribution": "VoxHakka／FormoSpeech yourtts-htia-240704（宋涵葳，四縣）",
  "license": "CC BY-NC 4.0"
}
```

另提供 `GET /api/voices`，回傳模型列出的所有腔調、語者與對應授權標註。

### 查詢工作狀態

```http
GET /api/tts/jobs/{id}
```

狀態依序為 `queued`、`running`、`done` 或 `error`。完成後 `audio_url` 為 `/audio/{hash}.wav`。

## 文字正規化

`backend/app/services/textnorm.py` 會在送出前處理：

- 阿拉伯數字轉中文數字（含小數、日期、價格、氣溫）
- `%` 轉「百分之」
- `、`、`；`、`：` 轉「，」
- 移除 `「」（）` 等 G2P 不支援的符號

若 G2P 仍回報不支援的詞彙，API 會回傳 `unknown_words`，前端會提示並提供「重新合成」。

## 快取

- 音檔與中繼資料存放於 `data/tts_samples/`
- 檔名為 `space + model + dialect + speaker + speed + text` 的 SHA-256 前 24 碼；不同腔調或語者會分開快取
- 啟動時會把 `frontend/public/audio/` 已发布的預錄音複製到快取目錄，避免部署後重新合成全部預覽音
- 相同文字與相同腔調／語者會直接命中快取，不再呼叫 Space
- `TTS_CACHE_ENABLED=0` 可停用快取

## 播放節奏

- `TTS_SPEED` 在 VoxHakka 上是 `length_scale`，**數值越大越慢**；目前設為 `1.15`，讓行情播報不那麼急促。
- `backend/app/services/broadcast.py` 會在每個廣播段落之間插入三個全形逗號。G2P 會把逗號轉成獨立的停頓 token，因此「氣象→行情」「行情→行情」之間約有一秒停頓；這些逗號只進 `tts_text`，不會顯示在頁面的廣播稿上。

## 限制

- VoxHakka Space 目前跑在 CPU 上，首次合成約 30–60 秒；休眠後可能更久。
- 各腔調的 G2P 支援詞彙不盡相同，若某腔調回報不支援詞彙，可切換語者或另一腔調再試。
- 未經母語者校稿，`data/broadcast_templates.json` 與 `data/hakka_lexicon.json` 仍為草稿。
- 氣象摘要目前沿用氣象署的華語用詞（例如「今天」、「明天」），TTS 會以客語讀音朗讀；後續可改寫為更道地的客語說法。
- 僅供非商業使用，請保留授權與出處標註。

## 手動測試

```powershell
$env:PYTHONPATH='backend'
python -X utf8 -c "from app.providers import tts_voxhakka; r=tts_voxhakka.synthesize('今晡日東勢市場，甜柿平均價一百零四元。'); print(r.audio_path, r.pinyin, r.cached)"
```
