# 布景與分鏡規則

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
| `{hang_on: chair_b}` | 衣物搭在椅背；會跟著椅子移動 |
| `{at: [x, y, z]}` | 只給掛牆（`mount: wall`）的資產，背面要貼牆 |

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

所有鏡頭要在兩人軸線同一側，程式會檢查；刻意越軸時加 `cross_axis: true`，之後以新的一側為準。

## 分工
顧問與主視覺設計由 GPT Astra 負責，由 `python -m src.astra` 呼叫（需先 `codex login`；雲端用 `codex login --device-auth`，由使用者自己在瀏覽器登入）。沒有 Codex 時改用 `docs/astra_brief.md` 手動貼到 ChatGPT。Astra 的位置或鏡頭建議要改回 YAML 重新渲染，不以生成圖為準。
