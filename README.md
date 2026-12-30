# IPTV 清單自動更新

每天自動掃描 33 台主機 + 45 主機 txt + 45 主機 8880，生成整理版 m3u 清單。

## 清單檔案

| 檔案 | 內容 |
|---|---|
| `playlists/33主機.m3u` | 33 台主機合併，大組下各主機小組、小組內細分 CCTV／衛視／地方台／港澳台新馬／國際／影視娛樂／體育／少兒教育／紀錄文旅／廣播／網絡直播／其他 |
| `playlists/45主機.m3u` | 45 主機 txt，按地區分組 |
| `playlists/45主機8880.m3u` | 45 主機 8880 `/live.m3u`，按原組分組（組名前綴 `45主機8880-`） |
| `playlists/合併.m3u` | 上面三份合併去重 |

已去掉：體育比賽場次、各地風景／慢直播、熊貓直播、公告、成人條目。常規體育頻道保留。
45 主機 8880 另去掉斗魚直播間、網絡電台、體育回放、女團／歌曲／舞曲、電影輪播。

## EPG 節目表

每份清單表頭帶 `x-tvg-url`，串 14 個 XMLTV 節目表：大陸台
`epg.112114.xyz/pp.xml`，港澳台新馬／國際 `epg1.168.us.kg` 的
Now／myTV SUPER／Singtel／愛爾達／HOY／港台／年代／天映／LSTime，
再加 CCSH/IPTV 的 `e.xml` 補大陸專門台／台灣台（單日表、更新滯後
約一天，補充台上午可能空白），再加 APTV pp
`epg.zsdc.eu.org/t.xml.gz` 多日表補 CETV／安多衛視／成都台等
（`epg.aptv.app/pp.xml.gz` 的直連，.gz 在 APTV 支援、映匣未真機驗），
最後加 ionull/epg 的 `parts/cn.xml.gz` 多日表補浙江新聞／錢江都市／
之江紀錄／深圳移動電視／廣州綜合等地方台（GitHub raw 自動更新），
最後加 sggc/SD-EPG 的 `sggc.xml.gz` 多日表補山東／河北／內蒙古／
新疆等地方台（602 台全有節目，GitHub raw 每日多次自動更新）。
合併清單 EPG 覆蓋約五成九（2026-12-30 補 sggc 後約 58.6%）。
`update.py` 按台名嚴格匹配給條目賦 `tvg-id`／`tvg-name`（對照表 `epg.json`），
匹配不到的不猜、不賦。大陸地方台多數沒有節目表源，覆蓋以央視／衛視／
港澳台為主。多 url 表頭已真機確認節目表可出。

## 自動更新

GitHub Actions 每天台北時間 03:17 自動執行（`.github/workflows/update.yml`），
也可以在 Actions 頁面手動點 **Run workflow** 立刻更新。
主機當天抓不到時保留上一版該主機條目，不因一次逾時刪台。
45 主機 8880 清單會波動成子集，抓到條數不到上一版六成時保留上一版。
每次結果寫在 [狀態.md](狀態.md)。

## 使用方式

合併清單訂閱地址（填進 APTV／映匣）：
`https://raw.githubusercontent.com/aamm308/iptv-playlist/main/playlists/合併.m3u`

## 維護

- 主機列表在 `hosts.json`，增刪主機改這裡。
- 掃描與分類邏輯在 `update.py`。
- 倉庫內不存放任何 token／帳密；Actions 用內建權限提交。
