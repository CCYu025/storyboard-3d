# 交接：《雪停之前》60 秒音樂短片

給接手製作動畫的 AI 或動畫師。目標是把 21 張分鏡關鍵格做成 60 秒、只有音樂、沒有對白的 MV。

## 從這裡開始
1. 讀 [`handoff/mv010/script.md`](handoff/mv010/script.md)：完整腳本，每鏡附分鏡圖、秒數、動作、運鏡、情緒、音樂、轉場。
2. 程式要用的資料在 [`handoff/mv010/shotlist.json`](handoff/mv010/shotlist.json)；用 Excel 看就開 `shotlist.csv`。
3. 先看 [`handoff/mv010/motion/previs.mp4`](handoff/mv010/motion/previs.mp4)：60 秒 3D 預演，每一鏡的攝影機實際怎麼動、走多快。
4. 逐鏡製作：完稿當第一格，貼上 [`motion/prompts.md`](handoff/mv010/motion/prompts.md) 的提示詞，運鏡對照該鏡的標示圖與預演短片，長度剪到 `seconds`。

## 故事
聖誕前夕的雪夜，一隻街貓在窗外看著一對說不出話的戀人。Ben 起身離開，貓擋住他的路；他想起去年在高雄聖誕樹下，兩人一起接住人造雪的那一刻，於是抱著貓回到店裡。
開場是貓在窗外往內看，結尾是貓在窗內往外看，兩鏡必須對得起來。

## 每鏡有什麼
| 檔案（`handoff/mv010/`） | 用途 |
|---|---|
| `boards/<id>.jpg` | 分鏡完稿，作為該鏡的起始關鍵格 |
| `clay/<id>.jpg` | 3D 灰模，人物、家具位置與鏡頭的唯一基準 |
| `depth/<id>.png` | 深度圖（16-bit，越白越近），可供深度控制 |
| `animatic.mp4` | 60 秒動態分鏡，含試聽配樂，關鍵格依節拍切換 |
| `music/guide.mp3` | 合成器試聽配樂，示範旋律與起伏，不是成品 |
| `music/score.mid` | 同一份音符的 MIDI，5 軌，可放進 DAW 換音色 |
| `motion/previs.mp4` | 60 秒 3D 運鏡預演，含鏡號、運鏡數值與音樂 |
| `motion/boards/<id>.jpg` | 運鏡標示圖：綠框開始、紅框結束、黃箭頭走位、藍圈焦點 |
| `motion/clips/<id>.mp4` | 單鏡預演（乾淨無字），可當運鏡參考影片輸入 |
| `motion/end/<id>.jpg` | 結束畫面灰模，核對最後一格的構圖 |
| `motion/prompts.md` | 21 段英文影片提示詞 |
| `motion/camera_path.json` | 每秒 24 格的機位、目標與對焦距離 |
| `topview/` | 各站位狀態的俯視圖與機位 |
| `blend/` | Blender 場景，依站位狀態分檔 |

`shotlist.json` 的 `camera` 是機位、目標與焦段，`visible` 是畫面中角色的世界座標，`reference_images` 是該鏡要附上的設定圖。

## 運鏡怎麼做
- **第一格就是完稿。** 運鏡從完稿出發，走到紅框結束。
- **一鏡只做一種運鏡。** 標示「固定」的鏡頭請鎖死攝影機，不要自動加推拉。全片約三分之一固定，是刻意留給表情與靜音段。
- **方向一律指畫面左右。** 人物的左右手才用角色自己的左右。
- **時間：** 每鏡只有 1.7–4.2 秒。模型若只能生成 5 秒以上，運鏡和動作仍要在 `seconds` 之內完成，再剪掉後段，不要把整段加速。
- **依工具選擇輸入：**
  1. 支援參考影片或運鏡控制：完稿＋`motion/clips/<id>.mp4`，最準。灰模只取運鏡，不取外觀。
  2. 支援首尾格：完稿當首格；尾格需先依 `motion/end/<id>.jpg` 畫成完稿風格，**不要直接拿灰模當尾格**。
  3. 只有圖生影片：完稿＋提示詞，再拿標示圖核對結果。
- **紅框超出綠框的鏡頭**（mv040、mv050、mv090、mv120、mv150、mv160、mv210）會露出原圖沒有的區域，請依灰模與場景設定圖補畫，生成後優先檢查。
- **每鏡驗收：** 起訖構圖對得上標示圖、人數與左右位置沒變、服裝沒變、固定鏡頭沒有漂移。

## 設定圖
| 類別 | 路徑（`assets/`） |
|---|---|
| 主角 Ann、Ben | `characters/<名字>/`：`turnaround` 轉面、`expressions` 表情、`outfit` 服裝細節；Ben 的 `coat` 是外出大衣 |
| 配角、動物 | `characters/extras.png`、`characters/animals.png` |
| 咖啡廳店內 | `sets/cafe_corner/`：`evening` 是本片用的傍晚版，另有四個方向與俯瞰 |
| 雪夜街道 | `sets/cafe_town/street.png` |
| 高雄聖誕樹廣場 | `sets/kaohsiung_plaza/plaza.png` |
| 道具 | `sets/cafe_corner/props_main.png`、`props_xmas.png` |
| 畫風 | `style/keyvisual.png`、`style/looks.yaml`（選定 `cel`） |
| 文字設定 | `characters/designs.yaml`、`sets/designs.yaml` |

## 不可更動
- 人物左右關係、站位、鏡頭角度以灰模為準。店內 Ann 在西側、Ben 在東側。從窗外看進去左右會相反，這是正確的。
- 畫風是日系賽璐璐：清楚線條、兩階陰影。臉、髮型、服裝照設定圖。
- 現在的段落是雪夜與暖色室內光，不可出現日光。
- 去年的段落在高雄：地面不積雪，飄的是燈光秀的人造雪，色調偏藍紫、更夢幻。
- 沒有對白、字幕、招牌文字或品牌。每鏡只能出現 `visible` 列出的角色；遠景群眾畫成剪影。

## 節拍
72 BPM，1 拍 0.833 秒，全片 72 拍、18 小節。每個剪接點都落在拍上，剪輯時請保留。
每鏡的音樂寫在 `music`。

## 配樂
方向：鋼琴＋音樂盒＋弦樂與大提琴，D 大調，72 BPM，4/4 拍，無人聲、無鼓組。
核心手法：主題分前後兩句。前半句停在懸著的 E，後半句才回到 D。前段只給前半句，回憶才第一次補完。

| 秒數 | 拍 | 鏡頭 | 音樂 | 和弦 |
|---|---|---|---|---|
| 0–10 | 0–12 | mv010–030 | 風聲，鋼琴單音，前半句兩次 | D 長音 |
| 10–23.3 | 12–28 | mv040–080 | 分解和弦、輕弦樂，句尾不解決 | Bm、Gmaj7、Em7、Asus |
| 23.3–37.5 | 28–45 | mv090–130 | 大提琴奏前半句，樂器逐一退出 | Bm、Gmaj7、Em7 |
| 37.5–40 | 45–48 | mv140 | **靜音 3 拍**，只留風聲 | 無 |
| 40–45.8 | 48–55 | mv150–160 | 音樂盒奏出完整主題 | D、Bm、G、A、D |
| 45.8–52.5 | 55–63 | mv170–190 | 音樂盒漸遠，鋼琴接回，弦樂漸強 | Em7、A |
| 52.5–55.8 | 63–67 | mv200 | 門鈴一聲（全片只用一次），全體奏前半句 | A、D、G |
| 55.8–60 | 67–72 | mv210 | 鋼琴獨自補完後半句，主和弦自然收尾 | Asus、D |

主題：前半句 A4 D5 F#5 E5（1、1、1.5、0.5 拍），後半句 G5 F#5 E5 D5（1、0.5、0.5、2 拍）。
修改音符請編輯 `scenes/mv010/score.py`，執行後會重新產生 MP3 與 MIDI。

## 成對的鏡頭
| 前 | 後 | 要保持 |
|---|---|---|
| mv030 窗外的觀眾 | mv210 雪停 | 同在窗外；貓由外到內 |
| mv060 她在等 | mv070 他避開 | 對稱的正反打 |
| mv180 他心軟了 | mv210 雪停 | Ben 在戶外穿大衣；結尾已在店內脫下，只穿毛衣 |
| mv050 兩杯咖啡 | mv120 沒動過的杯子 | 同樣向右橫移，第二次椅子已空 |
| mv090 起身 | mv190 燭火一晃 | 同方向；Ben 的座位空了 |
| mv110 門前 | mv200 回來 | 同一機位；Ben 由背對變成面向 |

## 尚未完成
- 配樂目前是合成器試聽版。正式版需換成真實樂器或高品質音源，並保留靜音與剪接點。
- 3D 預演只有攝影機、焦點與走位。表情、手勢、雪、燭火與白氣沒有動，請照 `performance` 與提示詞製作。
- 高雄廣場除樹高外，尺寸是看照片目測，不是測量值。
- 本片參考實際的公共聖誕燈飾造型。公開或商用前，請向主辦單位確認使用方式。

## 修改場景後重新產生
只改 `scenes/mv010/*.yaml` 與 `assets/catalog.yaml`，規則見 [`CLAUDE.md`](CLAUDE.md)。安裝方式見 [`README.md`](README.md)。

```bash
python -m src.cli scenes/mv010 --check               # 只檢查空間，不需要 Blender
python -m src.cli scenes/mv010 --shots mv010         # 重新渲染灰模與深度
python -m src.astra paint scenes/mv010 --shots mv010 # 重新上色，需要 Codex CLI 與 ChatGPT 帳號
python -m src.motion scenes/mv010 boards             # 運鏡標示圖；運鏡寫在 motion.yaml
python -m src.motion scenes/mv010 previs             # 3D 預演，需要 Blender，全片約 30 分鐘
python -m src.motion scenes/mv010 join               # 接成 60 秒並配樂
python -m src.export scenes/mv010                    # 重建 handoff/mv010
```
`output/` 不在 repo 裡。新環境要先完整渲染並上色 21 鏡，才能執行最後一步。
