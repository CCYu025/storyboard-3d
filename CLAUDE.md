# 布景與分鏡規則

接手製作 MV 動畫請先讀 [HANDOFF.md](HANDOFF.md)；本檔是修改 3D 場景時的規則。

## 流程
1. 改 `scenes/<id>/scene.yaml`、`shots.yaml`，不要手改 `output/`。
2. 跑 `python -m src.cli scenes/<id> --check`，依錯誤訊息修到通過。
3. 看 `topview.png` 確認站位與機位。
4. 渲染後逐張看灰模圖，確認構圖符合該鏡的 action。

## 座標
公尺、Z 向上、原點在底部中心、資產正面朝 -Y。north=+Y、east=+X。方位角 0=north，順時針。

## 位置關係（place 只能選一種）
| 寫法 | 意義 |
|---|---|
| `{at: [x, y]}` 或 `{at: 站位名}` | 絕對位置；優先使用 catalog 的 marks |
| `{from: table, dir: west, m: 0.75}` | 在 table 西側，中心距 0.75m |
| `{on: table, toward: ann, m: 0.2}` | 放在檯面，從中心往 ann 偏 0.2m；也可用 `dir: north` 指定方位 |
| `{sit_on: chair_a}` | 坐下；身體方向跟椅子 |
| `{hang_on: chair_b}` | 衣物搭在椅背，或角色手持、懷抱的東西（傘、貓）；會跟著移動 |
| `{at: [x, y, z]}` | 掛牆（`mount: wall`）的資產，背面要貼牆；或放在窗台等場景平面上的東西 |

- `facing`：物件 id、方位名或角度。坐著時只轉頭（最多 80 度）。
- 姿勢可省略：有 `sit_on` 就是 sit，否則 stand。`sit_reach` 必須搭配 `reach: <有 grip 的物件>`。
- 桌椅靠窗或靠牆，走道留空；catalog 的 `keep_clear` 是門口、走道與吧檯內場的淨空區，落地道具侵入會報錯。
- 能用關係就不要用絕對座標，移動一件物品時相關的人事物才會跟著走。

## 鏡頭
| type | 欄位 |
|---|---|
| wide | subjects、from（方位角）、height、fill |
| ots | over、subject、shoulder（over 角色自己的左／右肩）、back、side（攝影機在 over 後方／外側的公尺數） |
| single | subject、size（ECU/CU/MCU/MS/FS）、angle（正值 = 角色左側） |
| insert | subjects（可用道具）、from、height、fill |
| view | at、look（[x, y, z]）、subjects（選填，用來檢查是否入鏡） |

運鏡寫在同資料夾的 `motion.yaml`（欄位說明在檔案開頭），改完跑 `python -m src.motion scenes/<id> check`：
會檢查攝影機路徑有沒有撞到東西、走位有沒有穿模、結束畫面是否仍看得到主體。

選填：title、framing（景別名稱）、move（沒有 motion.yaml 時的運鏡文字）、emotion、music、cut（轉場）、counts（拍數，搭配場景的 bpm 自動算秒數）、
ref（`street` / `plaza`，上色時用的地點設定圖）、wear（換裝，例如 `{ben: coat}`）、state（站位狀態）、
gesture（灰模做不出的手勢；上色時只開放手臂與手，站位不變）、absent（設定圖裡有、但這一鏡已不在的東西，避免連戲錯誤）。

## 一場戲多種站位
`scene.yaml` 可用 `base: sc010` 沿用另一場的物件、`add` 追加物件、`states` 定義站位變化。鏡頭以 `state` 指定狀態，每個狀態分開檢查與渲染。
狀態只寫差異：物件設為 null 代表移除，欄位設為 null 代表拿掉該欄位；狀態直接給 `set` 與 `objects` 則是整個換景（範例：mv010 的 memory）。

所有鏡頭要在兩人軸線同一側，程式會檢查；刻意越軸時加 `cross_axis: true`，之後以新的一側為準。

## 分工
顧問與主視覺設計由 GPT Astra 負責，由 `python -m src.astra` 呼叫（需先 `codex login`；雲端用 `codex login --device-auth`，由使用者自己在瀏覽器登入）。沒有 Codex 時改用 `docs/astra_brief.md` 手動貼到 ChatGPT。Astra 的位置或鏡頭建議要改回 YAML 重新渲染，不以生成圖為準。
