# storyboard-3d

用 YAML 描述布景與鏡頭，由程式解算空間位置，Blender 輸出灰模圖、深度圖與分鏡表。

```
scene.yaml + shots.yaml → 格式驗證 → 解算座標 → 空間檢查 → 俯視圖 → Blender 渲染 → storyboard.html
```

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
輸出在 `output/<場景 id>/`，其中 `scene.blend` 可用 Blender 5.2 以上開啟。

## 設計決策
- **YAML 是唯一來源**。`.blend` 每次重新產生，在 Blender 裡手動改的內容不會保留。
- **幾何只算一次**。`solve.py` 產生一份形狀清單，檢查、俯視圖和渲染共用。
- **檢查不依賴 Blender**，AI 能快速反覆修正布景。
- 碰撞用包圍盒計算，圓形物件會略為保守（實際沒碰到也可能報穿模）。

## 目前限制
- 資產只支援基本形狀，尚未支援匯入 `.glb`。
- 遮擋檢查只看臉部中心；180 度軸線需看俯視圖人工確認。
