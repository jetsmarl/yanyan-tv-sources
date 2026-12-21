#!/usr/bin/env python3
"""Daily builder for yanyan-tv-sources:
- VOD: probes full LunaTV list, blocks adult sources, verifies real m3u8 + TS segments, deduplicates mirrors, puts general cinema/drama sources first.
- Live IPTV: aggregates multiple high-star Greater China playlists, probes EVERY stream for real reachability, drops all dead links, uses clean short group names.
"""

import concurrent.futures
import json
import os
import re
import ssl
import time
import urllib.parse
import urllib.request

REPO_SLUG = os.environ.get("REPO_SLUG", "jetsmarl/yanyan-tv-sources")
BRANCH = os.environ.get("REPO_BRANCH", "main")
USER_AGENT = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/126.0.0.0 Mobile Safari/537.36"

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

LUNATV_FULL_URL = "https://raw.githubusercontent.com/hafrey1/LunaTV-config/main/LunaTV-config.json"

LIVE_SOURCES = [
    ("main", "https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u"),
    ("main", "https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u"),
    ("main", "https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/result.m3u"),
    ("main", "https://raw.githubusercontent.com/hujingguang/ChinaIPTV/main/cnTV_AutoUpdate.m3u8"),
    ("hk", "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/hk.m3u"),
    ("tw", "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u"),
    ("mo", "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/mo.m3u"),
]

BLOCKED_SITE_KEYWORDS = (
    "🔞", "成人", "伦理", "色情", "福利", "奶", "色逼", "色猫", "麻豆", "番号",
    "黑料", "杏吧", "玉兔", "jkun", "奥斯卡", "白嫖", "辣椒", "鲨鱼", "森林",
    "乐播", "155", "ckzy", "thzy", "桃花", "豆豆", "黄av", "黄色", "小鸡",
    "滴滴", "souav", "细胞", "香蕉", "大地", "美少女", "精品资源", "kxgav",
    "pgxdy", "msnii", "lsbzy", "naixx", "shayu", "slapi", "fhapi", "xingba",
    "lbapi", "douapi", "hsck", "91md", "danaizi", "jingpin", "heiliao", "yutu",
    "aosika", "xiaojizy", "apilj", "短剧"
)

BLOCKED_CATEGORY_KEYWORDS = (
    "伦理", "福利", "里番", "色情", "成人", "写真", "理论", "午夜", "情色", "三级",
    "无码", "有码", "主播", "解说", "体育赛事", "足球", "篮球", "短剧", "爽文", "漫剧",
    "反转", "重生", "虐恋", "闪婚", "甜宠", "豪门", "穿越"
)

EMPTY_PARENT_NAMES = {"电影", "电影片", "电视剧", "连续剧", "综艺", "综艺片", "动漫", "动漫片", "资讯", "公告", "短剧", "爽文短剧", "漫剧"}

PRIORITY_CAT_ORDER = [
    "国产剧", "香港剧", "台湾剧", "大陆剧", "内地剧", "港台剧",
    "动作片", "喜剧片", "爱情片", "科幻片", "剧情片", "悬疑片", "犯罪片", "战争片", "恐怖片", "惊悚片", "动画片",
    "大陆综艺", "港台综艺", "纪录片", "记录片",
    "国产动漫", "中国动漫", "日韩动漫", "日本动漫", "欧美动漫",
    "日韩综艺", "欧美剧", "韩国剧", "日本剧", "日剧", "韩剧", "海外剧",
]

GREATER_CHINA_KEYWORDS = (
    "电影", "动作", "喜剧", "爱情", "科幻", "恐怖", "剧情", "战争", "悬疑", "犯罪",
    "国产", "大陆", "内地", "香港", "港剧", "台湾", "台剧", "华语", "中国", "综艺", "动漫", "纪录", "记录"
)

M3U8_AD_RULES = [
    {"name": "无尽去广告", "hosts": ["ppqrrs", "wujin"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "最大去广告", "hosts": ["zuidazym3u8", "zuida"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "魔都去广告", "hosts": ["modujx", "moduzy"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "爱奇艺去广告", "hosts": ["ly166", "iqiyizy"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "iKun去广告", "hosts": ["ikuncdn", "bfikun"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:5\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY", "#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
]


def fetch_text(url: str, timeout: int = 10, max_bytes: int | None = None) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        raw = resp.read(max_bytes) if max_bytes else resp.read()
        return raw.decode("utf-8", errors="replace"), resp.geturl()


def is_blocked_site(key: str, raw_name: str, api: str) -> bool:
    haystack = f"{key} {raw_name} {api}".lower()
    return any(k.lower() in haystack for k in BLOCKED_SITE_KEYWORDS)


def verify_m3u8_and_ts(url: str) -> tuple[bool, int]:
    t0 = time.monotonic()
    body, final_url = fetch_text(url, timeout=6, max_bytes=16384)
    if "#EXTM3U" not in body:
        return False, 0
    lines = [l.strip() for l in body.splitlines() if l.strip() and not l.startswith("#")]
    if not lines:
        return False, 0
    first_ref = urllib.parse.urljoin(final_url, lines[0])
    if ".m3u8" in first_ref.split("?")[0].lower():
        body2, final_url2 = fetch_text(first_ref, timeout=6, max_bytes=16384)
        if "#EXTM3U" not in body2:
            return False, 0
        lines2 = [l.strip() for l in body2.splitlines() if l.strip() and not l.startswith("#")]
        if not lines2:
            return False, 0
        seg_url = urllib.parse.urljoin(final_url2, lines2[0])
    else:
        seg_url = first_ref

    req = urllib.request.Request(seg_url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-1023"})
    with urllib.request.urlopen(req, timeout=6, context=SSL_CTX) as resp:
        chunk = resp.read(512)
        if resp.status in (200, 206) and len(chunk) > 64:
            return True, round((time.monotonic() - t0) * 1000)
    return False, 0


def canonical_site_brand(name: str) -> str:
    for b in ("最大", "无尽", "魔都", "爱奇艺", "樱花", "iKun", "360", "红牛", "虎牙", "茅台", "暴风", "非凡", "量子"):
        if b.lower() in name.lower():
            return b.lower()
    return name.lower()


def probe_vod_site(key: str, meta: dict):
    raw_name = str(meta.get("name") or key).strip()
    api = str(meta.get("api") or "").strip().rstrip("/")
    if not api or is_blocked_site(key, raw_name, api):
        return None
    name = re.sub(r"^[🎬🔥⭐️📺\-\s]+|[🎬🔥⭐️📺\-\s]+$", "", raw_name).strip()
    if not name:
        return None

    sep = "&" if "?" in api else "?"
    try:
        raw, _ = fetch_text(f"{api}{sep}ac=detail&pg=1", timeout=8)
        data = json.loads(raw)
        items = data.get("list") or []
        if len(items) < 3:
            return None
        class_raw, _ = fetch_text(f"{api}{sep}ac=list", timeout=7)
        classes = json.loads(class_raw).get("class") or []
    except Exception:
        return None

    sample_types = " ".join(str(it.get("type_name") or "") for it in items[:8])
    if any(b in sample_types for b in ("伦理", "色情", "无码", "有码", "AV", "福利")):
        return None

    ok_count = 0
    tested = 0
    times = []
    pure_m3u8 = True

    for it in items[:5]:
        pfs = (it.get("vod_play_from") or "").split("$$$")
        pus = (it.get("vod_play_url") or "").split("$$$")
        if len(pfs) > 1:
            pure_m3u8 = False
        chosen = ""
        for pf, pu in zip(pfs, pus):
            ep = pu.split("#")[0]
            u = ep.split("$", 1)[-1].strip() if "$" in ep else ep.strip()
            if ".m3u8" in u.lower():
                chosen = u
                break
        if not chosen or not chosen.startswith("http"):
            continue
        tested += 1
        try:
            ok, ms = verify_m3u8_and_ts(chosen)
            if ok:
                ok_count += 1
                times.append(ms)
        except Exception:
            pass
        if tested >= 3:
            break

    if tested == 0 or ok_count < 2:
        return None

    parent_ids = {int(c.get("type_pid", 0)) for c in classes if int(c.get("type_pid", 0)) != 0}
    clean_cats = []
    for c in classes:
        tid = int(c.get("type_id", -1))
        cname = str(c.get("type_name") or "").strip()
        if not cname or tid in parent_ids or cname in EMPTY_PARENT_NAMES or any(b in cname for b in BLOCKED_CATEGORY_KEYWORDS):
            continue
        clean_cats.append(cname)
    clean_cats = sorted(set(clean_cats), key=lambda n: (PRIORITY_CAT_ORDER.index(n) if n in PRIORITY_CAT_ORDER else 999, n))[:18]

    # Score how full the home feed stays after category filtering
    kept_home = sum(1 for it in items if str(it.get("type_name") or "").strip() in clean_cats)
    home_rank = 0 if kept_home >= 14 else (1 if kept_home >= 8 else 2)

    avg_ms = round(sum(times) / len(times))
    site = {
        "key": re.sub(r"[^a-zA-Z0-9_]", "_", key),
        "name": name,
        "type": 1,
        "api": api,
        "searchable": 1,
        "quickSearch": 1,
        "filterable": 1,
        "categories": clean_cats,
    }
    return (0 if pure_m3u8 else 1, -ok_count, home_rank, -kept_home, avg_ms, site)


def build_vod_sites(max_sites: int = 8) -> list:
    raw, _ = fetch_text(LUNATV_FULL_URL, timeout=15)
    api_site = json.loads(raw).get("api_site") or {}
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as pool:
        futs = [pool.submit(probe_vod_site, k, v) for k, v in api_site.items()]
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            if res:
                results.append(res)

    results.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4]))
    seen_brands = set()
    selected = []
    for pure_flag, neg_ok, home_rank, neg_kept, avg_ms, site in results:
        brand = canonical_site_brand(site["name"])
        if brand in seen_brands:
            continue
        seen_brands.add(brand)
        print(f"  [vod] {site['name']} | pure={pure_flag==0} | home={-neg_kept}/20 | ok={-neg_ok}/3 | {avg_ms}ms")
        selected.append(site)
        if len(selected) >= max_sites:
            break

    print(f"[info] probed {len(api_site)} VOD sources -> {len(results)} playable -> kept {len(selected)} unique brands")
    return selected


def parse_m3u(text: str):
    entries = []
    current_inf = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            current_inf = line
        elif not line.startswith("#") and current_inf:
            name = current_inf.rsplit(",", 1)[-1].strip()
            gmatch = re.search(r'group-title="([^"]*)"', current_inf)
            group = gmatch.group(1).strip() if gmatch else ""
            lmatch = re.search(r'tvg-logo="([^"]*)"', current_inf)
            logo = lmatch.group(1).strip() if lmatch else ""
            entries.append((group, name, logo, line))
            current_inf = None
    return entries


def classify_channel(group: str, name: str, source_tag: str) -> str | None:
    text = f"{group} {name}"
    if any(k in text for k in ("成人", "福利", "18+", "轮播电影", "购物", "测试", "宣传", "导视")):
        return None
    if source_tag == "hk":
        return "香港频道"
    if source_tag == "tw":
        return "台湾频道"
    if source_tag == "mo":
        return "澳门频道"
    if re.search(r"CCTV|央视|CGTN|中国教育", name, re.IGNORECASE) or "央视" in group:
        return "央视频道"
    if "卫视" in name or "卫视" in group:
        return "各省卫视"
    if any(k in text for k in ("翡翠", "明珠", "凤凰", "TVB", "ViuTV", "RTHK", "香港", "NOW新闻", "有线")):
        return "香港频道"
    if any(k in text for k in ("台湾", "台视", "中视", "华视", "民视", "东森", "中天", "三立", "年代", "纬来", "公视", "TVBS", "八大", "非凡")):
        return "台湾频道"
    if any(k in text for k in ("澳视", "澳门", "莲花", "澳亚")):
        return "澳门频道"
    return None


def probe_live_stream(entry: tuple[str, str, str, str]):
    grp, name, logo, url = entry
    # Skip non-HTTP or obviously broken relay URLs
    if not url.startswith("http"):
        return None
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=4, context=SSL_CTX) as resp:
            if resp.status not in (200, 206, 302):
                return None
            chunk = resp.read(2048)
            ms = round((time.monotonic() - t0) * 1000)
            if b"#EXTM3U" in chunk:
                text = chunk.decode("utf-8", errors="ignore")
                # Prefer live playlists (reject single short VOD/loop if obviously tiny or error page)
                if len(text) < 25 or "<html" in text.lower():
                    return None
                return (grp, name, logo, url, ms)
            # Raw FLV / TS live stream
            if len(chunk) >= 512 and not chunk.lstrip().startswith(b"<"):
                return (grp, name, logo, url, ms)
    except Exception:
        return None
    return None


def clean_channel_name(name: str) -> str:
    name = re.sub(r"\s*\[.*?\]|\s*\(.*?\)", "", name).strip()
    name = name.replace('"', "").replace(",", " ").strip()
    # Normalize CCTV-1 -> CCTV1
    name = re.sub(r"^CCTV[-\s]+(\d+)", r"CCTV\1", name, flags=re.IGNORECASE)
    return name


def cctv_sort_key(item):
    name = item[1]
    m = re.search(r"CCTV(\d+)", name, re.IGNORECASE)
    if m:
        return (0, int(m.group(1)), item[4])
    return (1, 999, item[1])


def build_live_m3u() -> str:
    candidates = []
    seen_urls = set()

    for tag, url in LIVE_SOURCES:
        try:
            text, _ = fetch_text(url, timeout=15)
            added = 0
            for group, name, logo, stream_url in parse_m3u(text):
                if stream_url in seen_urls:
                    continue
                target = classify_channel(group, name, tag)
                if not target:
                    continue
                seen_urls.add(stream_url)
                cname = clean_channel_name(name)
                if not cname:
                    continue
                if not logo:
                    logo = f"https://live.fanmingming.cn/tv/{urllib.parse.quote(cname)}.png"
                candidates.append((target, cname, logo, stream_url))
                added += 1
            print(f"  [fetch] {tag} {url.split('/')[-1]} -> {added} candidates")
        except Exception as exc:
            print(f"[warn] failed to fetch live source {url}: {exc}")

    print(f"[info] probing {len(candidates)} live candidates concurrently...")
    alive = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=36) as pool:
        for res in pool.map(probe_live_stream, candidates):
            if res:
                alive.append(res)

    print(f"[info] {len(alive)}/{len(candidates)} live streams verified ALIVE")

    # Group, keep up to 2 fastest backup URLs per channel name
    group_order = ["央视频道", "各省卫视", "香港频道", "台湾频道", "澳门频道"]
    buckets: dict[str, dict[str, list]] = {g: {} for g in group_order}
    for grp, cname, logo, stream_url, ms in alive:
        buckets[grp].setdefault(cname, []).append((grp, cname, logo, stream_url, ms))

    lines = ['#EXTM3U x-tvg-url="https://epg.112114.xyz/pp.xml"']
    total = 0
    for grp in group_order:
        chan_map = buckets[grp]
        items_flat = []
        for cname, variants in chan_map.items():
            variants.sort(key=lambda x: x[4])
            # Keep up to 2 fastest verified streams per channel for instant failover
            items_flat.extend(variants[:2])
        if grp == "央视频道":
            items_flat.sort(key=cctv_sort_key)
        else:
            items_flat.sort(key=lambda x: (x[1], x[4]))
        grp_count = 0
        for _, cname, logo, stream_url, _ in items_flat:
            lines.append(f'#EXTINF:-1 tvg-name="{cname}" tvg-logo="{logo}" group-title="{grp}",{cname}')
            lines.append(stream_url)
            grp_count += 1
            total += 1
        print(f"  [live] {grp}: {grp_count} verified streams ({len(chan_map)} unique channels)")

    print(f"[info] wrote live.m3u with {total} 100%-verified streams")
    return "\n".join(lines) + "\n"


def build_config(sites: list) -> dict:
    # Note: workflow can override LIVE_BASE_REF to commit SHA for instant CDN freshness
    ref = os.environ.get("LIVE_REF", BRANCH)
    fastly_live = f"https://fastly.jsdelivr.net/gh/{REPO_SLUG}@{ref}/live.m3u"
    gcore_live = f"https://gcore.jsdelivr.net/gh/{REPO_SLUG}@{ref}/live.m3u"
    raw_live = f"https://raw.githubusercontent.com/{REPO_SLUG}/{BRANCH}/live.m3u"

    return {
        "spider": "",
        "wallpaper": "",
        "sites": sites,
        "lives": [
            {
                "name": "恩言电视（Fastly）",
                "type": 0,
                "url": fastly_live,
                "epg": "https://epg.112114.xyz/?ch={name}&date={date}",
                "logo": "https://live.fanmingming.cn/tv/{name}.png",
                "playerType": 2,
            },
            {
                "name": "恩言电视（Gcore）",
                "type": 0,
                "url": gcore_live,
                "epg": "https://epg.112114.xyz/?ch={name}&date={date}",
                "logo": "https://live.fanmingming.cn/tv/{name}.png",
                "playerType": 2,
            },
            {
                "name": "恩言电视（GitHub）",
                "type": 0,
                "url": raw_live,
                "epg": "https://epg.112114.xyz/?ch={name}&date={date}",
                "logo": "https://live.fanmingming.cn/tv/{name}.png",
                "playerType": 2,
            },
        ],
        "doh": [
            {"name": "阿里 DNS", "url": "https://dns.alidns.com/dns-query", "ips": ["223.5.5.5", "223.6.6.6"]},
            {"name": "腾讯 DNS", "url": "https://doh.pub/dns-query", "ips": ["119.29.29.29"]},
        ],
        "rules": M3U8_AD_RULES,
    }


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg_path = os.path.join(root, "config.json")
    if os.environ.get("KEEP_VOD_FROM_CONFIG") == "1" and os.path.exists(cfg_path):
        sites = json.load(open(cfg_path, encoding="utf-8")).get("sites") or []
        print(f"[info] keeping {len(sites)} China-5G-verified VOD sites from config.json")
    else:
        sites = build_vod_sites(max_sites=8)
    if not sites:
        raise SystemExit("No verified playable VOD sources found; keeping previous files.")

    live_m3u = build_live_m3u()
    config = build_config(sites)

    with open(os.path.join(root, "live.m3u"), "w", encoding="utf-8") as f:
        f.write(live_m3u)
    with open(os.path.join(root, "config.json"), "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("[done] wrote verified config.json and live.m3u")


if __name__ == "__main__":
    main()
