#!/usr/bin/env python3
"""每日掃 33 台主機 + 45 主機 txt + 45 主機 8880，生成整理版 m3u。

規則（用戶既定）：大組下各主機小組、小組內細分 CCTV 等組；
去掉體育比賽場次、各地風景/慢直播、熊貓、公告、成人條目；URL 去重。
主機當天抓不到時保留上一版該主機條目，不因一次逾時刪台。
45 主機 8880（/live.m3u）另去掉斗魚直播間、網絡電台、體育回放、
女團/歌曲/舞曲、電影輪播等非電視直播組；該主機清單會波動成子集
（2026-12-28 實測 4,651 條與 1,042 條交替），抓到條數不到上一版
六成時視為子集/限流，保留上一版，不刪台。
"""
import concurrent.futures
import datetime
import json
import pathlib
import re
import urllib.request

ROOT = pathlib.Path(__file__).parent
UA = {"User-Agent": "AptvPlayer/1.0"}
# EPG（XMLTV）：大陸台用 epg.112114.xyz，港澳台新馬/國際用 epg1.168.us.kg
# 9 個新鮮檔（2026-12-29 查證皆更新到 1 月初；過期檔 astro/viutv/nba/
# lotus/starhub 殼已排除），再加 CCSH/IPTV e.xml 補大陸專門台/台灣台
# （單日表、更新滯後約一天，補充台上午可能空白；用未壓縮版，
# .gz 播放器支援未驗），再加 APTV pp（epg.zsdc.eu.org/t.xml.gz，
# epg.aptv.app/pp.xml.gz 的直連，多日表補 CETV/安多/成都等台；
# aptv.app 域名預設 UA 被 Cloudflare 403，故用直連，
# .gz 在 APTV 本家支援、映匣未真機驗），最後加 ionull/epg cn.xml.gz
# 多日表補浙江新聞/錢江都市/之江紀錄/深圳移動電視/廣州綜合等地方台
# （122 台、GitHub raw 自動更新、無未壓縮版；福建 8 台是 2026-03 舊表，
# 排最後讓現行源優先，不受影響），最後加 sggc/SD-EPG sggc.xml.gz
# 多日表補山東/河北/內蒙古/新疆等地方台（602 台全有節目、GitHub raw
# 每日多次自動更新、無未壓縮版；通用名 id 排最後讓現行源優先）。
# 表頭 x-tvg-url 逗號串多檔，
# 2026-12-30 用戶真機確認節目表出來，多 url 表頭定案。
EPG_URLS = [
    "https://epg.112114.xyz/pp.xml",
    "https://epg1.168.us.kg/nowplayer.now.com.xml",
    "https://epg1.168.us.kg/mytvsuper.com.xml",
    "https://epg1.168.us.kg/singtel.com.xml",
    "https://epg1.168.us.kg/eltaott.xml",
    "https://epg1.168.us.kg/hoy.tv.xml",
    "https://epg1.168.us.kg/rthk.hk.xml",
    "https://epg1.168.us.kg/era_news_epg.xml",
    "https://epg1.168.us.kg/celestial_epg.xml",
    "https://epg1.168.us.kg/lstime_epg.xml",
    "https://raw.githubusercontent.com/CCSH/IPTV/refs/heads/main/e.xml",
    "https://epg.zsdc.eu.org/t.xml.gz",
    "https://raw.githubusercontent.com/ionull/epg/refs/heads/main/parts/cn.xml.gz",
    "https://github.com/sggc/SD-EPG/raw/main/EPG/sggc.xml.gz",
]
# 台名（正規化後）-> [tvg-id, tvg-name]；來源：112114 頻道表 +
# 2026-12-25 嚴格匹配審核過的港澳台對照（跨檔 id 衝突 12 個已排除不賦）+
# 2026-12-29 CCSH 獨有台名（精確/後綴變體匹配審核；與 CCSH 撞 id 的
# 223/31/32/321 舊映射已移除防串台，現行清單 0 條在用）+
# 2026-12-30 APTV pp 獨有台名（CETV1/2、安多衛視、四川鄉村、中國天氣、
# 北京紀實科教、CGTN英語/紀錄、峨眉電影、成都 CDTV1-6，逐項審核；
# 熱播劇場/精選等通用名歧義未賦，SCTV 編號對應說法不一未賦）+
# 2026-12-30 ionull cn 補映射（漳州新聞綜合->漳州新聞、浙江新聞、
# 廣州綜合、廣東體育台->廣東體育、東方衛視4K->東方衛視，逐項審核；
# 與現行 12 檔重疊 81 個 id 全是同台，無串台風險）+
# 2026-12-30 別名補覆蓋 60 鍵（江蘇教育/CETV4/農林衛視/吉林各台/
# 廣東民生/CNA 等寫法變體，逐個查過有當日起節目；壹電視電影 id 223
# 與 Now HISTORY 撞、Love Nature 4K id 218 與 CCSH GoodTV2 撞、
# 大灣區衛視（海外版）地區變體，三鍵剔除防串台）+
# 2026-12-30 sggc 補映射 98 鍵（台名精確對上 sggc id；家庭影院/
# 精彩影视/精选/热播剧场/魅力时尚通用名剔除防串台）+陝西三台變體
# （新聞資訊/都市青春/體育休閒頻道），另陝西秦腔/銀齡頻道原映射
# CCSH 1963/1962 已不在任何現行檔，改指 sggc 同名台。
EPG_MAP = {}
_epg_path = ROOT / "epg.json"
if _epg_path.exists():
    EPG_MAP = json.loads(_epg_path.read_text(encoding="utf-8"))
CAT_ORDER = ["CCTV", "衛視", "地方台", "港澳台新馬", "國際", "影視娛樂",
             "體育", "少兒教育", "紀錄文旅", "廣播", "網絡直播", "其他"]
LOCAL = set("四川 江苏 浙江 广东 福建 内蒙古 山西 湖南 河南 山东 陕西 海南 湖北 贵州 江西 "
            "云南 广西 安徽 新疆 上海 天津 河北 黑龙江 甘肃 青海 辽宁 西藏 北京 重庆 吉林 "
            "宁夏 地方台 地方 地方频道 吉林地方台".split())
DROP_GROUP_PREFIX = ("体育-今天", "体育-明天", "体育-昨天")
DROP_WORDS = ("景观", "风景", "慢直播", "公告", "更新时间", "欢迎使用", "成年", "成人")
# 45 主機 8880 非電視直播組（斗魚直播間/電台/女團/歌曲/舞曲/輪播）
DROP_8880_GROUP_WORDS = ("斗鱼", "斗魚", "电台", "電台", "女团", "女團",
                         "轮播", "輪播", "热门歌曲", "熱門歌曲", "舞曲")


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def categorize(orig, name):
    clean = re.sub(r"【[^】]+】$", "", name).strip()
    if re.match(r"(?i)^(CCTV|CGTN|CETV)", clean):
        return "CCTV"
    if orig in ("港澳台", "香港", "澳门", "台湾", "新加坡", "马来西亚"):
        return "港澳台新馬"
    if orig.startswith("Xumo") or orig in ("国际", "国际频道", "韩国", "日本"):
        return "國際"
    if re.search(r"卫视(4K|HD|高清)?$", clean) or orig in ("卫视", "卫视频道", "地方卫视"):
        return "衛視"
    if orig in ("体育", "体育台", "🏀体育频道", "红牛轮播"):
        return "體育"
    if orig in ("少儿", "少儿台", "儿童频道", "教育"):
        return "少兒教育"
    if orig in ("影视", "电影频道", "电影台", "娱乐时尚", "娱乐综艺", "综艺",
                "音乐频道", "春晚频道", "轮播", "百视通", "数字频道", "新闻"):
        return "影視娛樂"
    if orig in ("文旅", "纪录频道", "纪实", "宠物"):
        return "紀錄文旅"
    if "广播" in orig:
        return "廣播"
    if orig in ("B站", "抖音", "虎牙", "斗鱼", "网络直播"):
        return "網絡直播"
    if orig in LOCAL or orig.startswith("山东-"):
        return "地方台"
    if orig in ("央视", "央视频", "央视2", "央视频道", "中央台", "央卫快播"):
        return "CCTV"
    return "其他"


def parse_m3u(text):
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if line.startswith("#EXTINF") and i + 1 < len(lines):
            url = lines[i + 1].strip()
            if not url or url.startswith("#"):
                continue
            g = re.search(r'group-title="([^"]*)"', line)
            out.append({"line": line, "group": g.group(1) if g else "",
                        "name": line.split(",", 1)[-1].strip(), "url": url})
    return out


def keep(orig, name, url):
    if not url.startswith(("http://", "https://")):
        return False
    if orig.startswith(DROP_GROUP_PREFIX) or orig == "赛事直播":
        return False
    if name.startswith("【预告】") and "vs" in name.lower():
        return False
    if orig in ("iPanda", "熊猫") or name.startswith("熊猫频道"):
        return False
    if any(w in orig or w in name for w in DROP_WORDS):
        return False
    return True


def retitle(entry, group_title):
    line = entry["line"]
    if 'group-title="' in line:
        line = re.sub(r'group-title="[^"]*"', f'group-title="{group_title}"', line)
    else:
        line = line.replace(",", f' group-title="{group_title}",', 1)
    return line


def previous_entries(path, host_name):
    """上一版檔案裡屬於該主機的條目（抓取失敗時保留）。"""
    if not path.exists():
        return []
    prefix = f"33主機-{host_name}-"
    return [e for e in parse_m3u(path.read_text(errors="ignore"))
            if e["group"].startswith(prefix)]


def scan_host(host, prev_path):
    try:
        entries = parse_m3u(fetch(host["url"]))
        if len(entries) < 10:
            raise ValueError(f"only {len(entries)} entries")
    except Exception as exc:  # 逾時/連不上：保留上一版，不判死
        kept = previous_entries(prev_path, host["name"])
        return host["name"], kept, f"抓取失敗（{type(exc).__name__}），保留上一版 {len(kept)} 條"
    kept = []
    for e in entries:
        orig = e["group"]
        if not keep(orig, e["name"], e["url"]):
            continue
        cat = categorize(orig, e["name"])
        name = e["name"] if e["name"].endswith(f"【{orig}】") or not orig \
            else f"{e['name']}【{orig}】"
        line = retitle(e, f"33主機-{host['name']}-{cat}")
        line = line.rsplit(",", 1)[0] + "," + name
        kept.append({"line": line, "url": e["url"], "cat": cat})
    kept.sort(key=lambda e: CAT_ORDER.index(e["cat"]))
    return host["name"], kept, f"抓到 {len(entries)} 條，保留 {len(kept)} 條"


def scan_45(url, prev_path):
    try:
        text = fetch(url)
        entries, group = [], "45主機"
        for raw in text.splitlines():
            raw = raw.strip()
            if not raw or "," not in raw:
                continue
            name, rest = raw.split(",", 1)
            if rest.strip() == "#genre#":
                group = name.strip()
                continue
            for u in rest.split("#"):
                u = u.strip()
                if u.startswith(("http://", "https://")):
                    entries.append({"name": name.strip(), "group": group, "url": u})
        if len(entries) < 100:
            raise ValueError(f"only {len(entries)} entries")
    except Exception as exc:
        kept = parse_m3u(prev_path.read_text(errors="ignore")) if prev_path.exists() else []
        kept = [{"line": e["line"], "url": e["url"]} for e in kept]
        return kept, f"抓取失敗（{type(exc).__name__}），保留上一版 {len(kept)} 條"
    kept = []
    for e in entries:
        if not keep(e["group"], e["name"], e["url"]):
            continue
        kept.append({"line": f'#EXTINF:-1 group-title="45主機-{e["group"]}",{e["name"]}',
                     "url": e["url"]})
    return kept, f"抓到 {len(entries)} 條，保留 {len(kept)} 條"


def scan_45_8880(url, prev_path):
    prev = []
    if prev_path.exists():
        prev = [{"line": e["line"], "url": e["url"]}
                for e in parse_m3u(prev_path.read_text(errors="ignore"))]
    entries, last_exc = None, None
    for _ in range(2):  # 主機不穩，失敗重試一次
        try:
            entries = parse_m3u(fetch(url, timeout=30))
            if len(entries) < 100:
                raise ValueError(f"only {len(entries)} entries")
            break
        except Exception as exc:
            entries, last_exc = None, exc
    if entries is None:
        return prev, f"抓取失敗（{type(last_exc).__name__}），保留上一版 {len(prev)} 條"
    kept, seen = [], set()
    for e in entries:
        orig = e["group"]
        if e["url"] in seen or not keep(orig, e["name"], e["url"]):
            continue
        if any(w in orig for w in DROP_8880_GROUP_WORDS):
            continue
        if orig.startswith("体育122"):  # 體育1226/1227 回放組
            continue
        seen.add(e["url"])
        kept.append({"line": retitle(e, f"45主機8880-{orig or '其他'}"),
                     "url": e["url"]})
    if prev and len(kept) < len(prev) * 0.6:
        return prev, (f"抓到 {len(entries)} 條，保留 {len(kept)} 條，"
                      f"不到上一版 {len(prev)} 條六成，疑子集/限流，保留上一版")
    return kept, f"抓到 {len(entries)} 條，保留 {len(kept)} 條"


def _epg_norm(s):
    s = re.sub(r"【[^】]*】$", "", (s or "").strip())
    return re.sub(r"[\s\-_·]", "", s)


def _epg_lookup(name, tvg_id):
    for cand in (name, tvg_id):
        n = _epg_norm(cand)
        if n in EPG_MAP:
            return EPG_MAP[n]
        m = re.match(r"^(CCTV\d+\+?|CCTV4K)", n)  # CCTV1综合 -> CCTV1
        if m and m.group(1) in EPG_MAP:
            return EPG_MAP[m.group(1)]
    return None


def apply_epg(line):
    """嚴格台名匹配才賦 tvg-id/tvg-name，匹配不到保留原屬性不猜。"""
    name = line.rsplit(",", 1)[-1].strip()
    m = re.search(r'tvg-id="([^"]*)"', line)
    hit = _epg_lookup(name, m.group(1) if m else "")
    if not hit:
        return line, False
    tid, tname = hit
    if 'tvg-id="' in line:
        line = re.sub(r'tvg-id="[^"]*"', f'tvg-id="{tid}"', line, count=1)
    else:
        line = line.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-id="{tid}"', 1)
    if 'tvg-name="' in line:
        line = re.sub(r'tvg-name="[^"]*"', f'tvg-name="{tname}"', line, count=1)
    else:
        line = line.replace(f'tvg-id="{tid}"',
                            f'tvg-id="{tid}" tvg-name="{tname}"', 1)
    return line, True


def write_playlist(path, entries):
    seen = set()
    out = ['#EXTM3U x-tvg-url="' + ",".join(EPG_URLS) + '"']
    matched = 0
    for e in entries:
        if e["url"] in seen:
            continue
        seen.add(e["url"])
        line, hit = apply_epg(e["line"])
        matched += hit
        out += [line, e["url"]]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return len(seen), matched


def main():
    cfg = json.loads((ROOT / "hosts.json").read_text(encoding="utf-8"))
    pl = ROOT / "playlists"
    pl.mkdir(exist_ok=True)
    p33, p45 = pl / "33主機.m3u", pl / "45主機.m3u"
    p8880 = pl / "45主機8880.m3u"

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(scan_host, h, p33) for h in cfg["hosts33"]]
        for fut in futs:
            name, kept, note = fut.result()
            results[name] = (kept, note)
    entries33 = []
    for h in cfg["hosts33"]:  # 按 hosts.json 順序輸出
        entries33 += results[h["name"]][0]
    entries45, note45 = scan_45(cfg["host45_txt"], p45)
    entries8880, note8880 = scan_45_8880(cfg["host45_8880"], p8880)

    n33, e33 = write_playlist(p33, entries33)
    n45, e45 = write_playlist(p45, entries45)
    n8880, e8880 = write_playlist(p8880, entries8880)
    nall, eall = write_playlist(pl / "合併.m3u", entries33 + entries45 + entries8880)

    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    lines = [f"# 更新狀態", "", f"最後更新：{now:%Y-%m-%d %H:%M}（台北時間）", "",
             f"- 33主機.m3u：{n33} 條（EPG 匹配 {e33}）",
             f"- 45主機.m3u：{n45} 條（EPG 匹配 {e45}）",
             f"- 45主機8880.m3u：{n8880} 條（EPG 匹配 {e8880}）",
             f"- 合併.m3u：{nall} 條（EPG 匹配 {eall}）", "", "## 各主機", ""]
    lines += [f"- {h['name']}：{results[h['name']][1]}" for h in cfg["hosts33"]]
    lines += [f"- 45主機 txt：{note45}", f"- 45主機 8880：{note8880}", ""]
    (ROOT / "狀態.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
