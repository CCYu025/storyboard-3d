# storyboard-3d

用 YAML 描述布景與鏡頭，由程式解算空間位置，Blender 輸出灰模圖、深度圖與分鏡表。

```
scene.yaml + shots.yaml → 格式驗證 → 解算座標 → 空間檢查 → 俯視圖 → Blender 渲染 → storyboard.html
```

> **接手製作 MV 動畫？** 從 [HANDOFF.md](HANDOFF.md) 開始。分鏡腳本在 [handoff/mv010/script.md](handoff/mv010/script.md)。

## 安裝
渲染需要 **Python 3.13**（`bpy` 的限制）；只做檢查與俯視圖時 3.10+ 即可。

```bash
pip install -r requirements.txt
```

## 使用
```bash
python -m src.cli scenes/sc010 --check          # 數秒：檢查 + 俯視圖
python -m src.cli scenes/sc010                  # 全部渲染 + 分鏡表
python -m src.cli scenes/sc010 --shots sh020    # 只重渲染一鏡
python -m pytest -q
```

### GPT Astra（用 ChatGPT 帳號，不需要 API key）
首次設定，需要 Node.js：
```bash
npm install -g @openai/codex
codex login                  # 雲端或沒有瀏覽器的環境改用 codex login --device-auth
```
雲端環境需開放 `auth.openai.com` 與 `chatgpt.com`。登入資訊在 `~/.codex`，不要放進 repo。

```bash
python -m src.astra review scenes/sc010               # 顧問審稿 → astra_review.md
python -m src.astra explore scenes/sc010 --shots sh020 --look cel_warm   # 畫風提案（looks.yaml）
python -m src.astra pick --look cel_warm              # 畫風定案
python -m src.astra style scenes/sc010                # 主視覺定稿 → assets/style/keyvisual.png
python -m src.astra paint scenes/sc010 --shots sh020  # 上畫風 → sh020_final.png、sh020_compare.png
python -m src.astra all scenes/sc010                  # 以上全部
```
角色設定圖（依序執行；外觀文字在 `assets/characters/designs.yaml`，`ref.png` 是定稿的臉與畫風）：
```bash
python -m src.sheets clay scenes/sc010          # 四個角度的灰模，需要 Blender
python -m src.sheets outfit scenes/sc010        # 時裝細節圖
python -m src.sheets turnaround scenes/sc010    # 轉面圖，以細節圖為準
python -m src.sheets expressions scenes/sc010   # 表情集，以轉面圖為準
```

場景與道具設定圖（場景文字在 `assets/sets/designs.yaml`）：
```bash
python -m src.setsheets clay scenes/sc010                  # 空景與道具灰模，需要 Blender
python -m src.setsheets sets scenes/sc010 --only master    # 先定全景，其他視角以它為準
python -m src.setsheets sets scenes/sc010 --only door_side counter_side south_side overview evening
python -m src.setsheets props scenes/sc010
```

街景、高雄廣場、配角、動物與外出大衣（mv010）：
```bash
python -m src.setsheets extra-clay scenes/mv010
python -m src.setsheets extra scenes/mv010 --only street plaza extras animals ben_coat
```
整理交接包（21 鏡都渲染並上色之後）：
```bash
python -m src.export scenes/mv010               # → handoff/mv010/
```

`*_compare.png` 用紅線疊上灰模輪廓，用來確認構圖沒有跑掉。會使用 ChatGPT 方案的額度。

輸出在 `output/<場景 id>/`，其中 `scene.blend` 可用 Blender 5.2 以上開啟。

## 設計決策
- **YAML 是唯一來源**。`.blend` 每次重新產生，在 Blender 裡手動改的內容不會保留。
- **幾何只算一次**。`solve.py` 產生一份形狀清單，檢查、俯視圖和渲染共用。
- **檢查不依賴 Blender**，AI 能快速反覆修正布景。
- 碰撞用包圍盒計算，圓形物件會略為保守（實際沒碰到也可能報穿模）。

## 目前限制
- 資產只支援基本形狀，尚未支援匯入 `.glb`。
- 遮擋檢查只看臉部中心。

## 授權
保留所有權利，公開僅供瀏覽，詳見 [LICENSE](LICENSE)。使用請先取得同意。
