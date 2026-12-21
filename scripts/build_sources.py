#!/usr/bin/env python3
"""Daily builder for yanyan-tv-sources: verifies real m3u8 + TS segments & Greater China IPTV."""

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

LUNATV_FULL_URL = "https://raw.githubusercontent.com/hafrey1/LunaTV-config/main/LunaTV-config.json"
MYIPTV_IPV4_URL = "https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u"
VBSKYCN_IPV4_URL = "https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u"
IPTV_ORG_HK_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/hk.m3u"
IPTV_ORG_TW_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u"
IPTV_ORG_MO_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/mo.m3u"

# Strict family-safe filter for source name / api key
BLOCKED_SITE_KEYWORDS = (
    "🔞", "成人", "伦理", "色情", "福利", "奶", "色逼", "色猫", "麻豆", "番号",
    "黑料", "杏吧", "玉兔", "jkun", "奥斯卡", "白嫖", "辣椒", "鲨鱼", "森林",
    "乐播", "155", "ckzy", "thzy", "桃花", "豆豆", "黄av", "黄色", "小鸡",
    "滴滴", "souav", "细胞", "香蕉", "大地", "美少女", "精品资源", "kxgav",
    "pgxdy", "msnii", "lsbzy", "naixx", "shayu", "slapi", "fhapi", "xingba",
    "lbapi", "douapi", "hsck", "91md", "danaizi", "jingpin", "heiliao", "yutu",
    "aosika", "xiaojizy", "apilj", "短剧"
)

# Block adult / irrelevant categories inside VOD sites
BLOCKED_CATEGORY_KEYWORDS = (
    "伦理", "福利", "里番", "色情", "成人", "写真", "理论", "午夜", "情色", "三级",
    "无码", "有码", "主播", "解说", "体育赛事", "足球", "篮球", "短剧", "爽文", "漫剧",
    "反转", "重生", "虐恋", "闪婚", "甜宠", "豪门", "穿越"
)

# Prefer Greater China + standard movie/TV categories
GREATER_CHINA_KEYWORDS = (
    "电影", "动作", "喜剧", "爱情", "科幻", "恐怖", "剧情", "战争", "悬疑", "犯罪",
    "国产", "大陆", "内地", "香港", "港剧", "台湾", "台剧", "华语", "中国", "综艺", "动漫", "纪录", "记录"
)

M3U8_AD_RULES = [
    {"name": "爱奇艺去广告", "hosts": ["ly166", "iqiyizy"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "iKun去广告", "hosts": ["ikuncdn", "bfikun"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:5\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY", "#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "魔都去广告", "hosts": ["modujx", "moduzy"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "无尽去广告", "hosts": ["ppqrrs", "wujin"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "最大去广告", "hosts": ["zuidazym3u8", "zuida"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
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
    """Verify m3u8 playlist (1-level variant allowed) AND first media segment returns 200/206 bytes."""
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
        # Fetch class list for clean categories
        class_raw, _ = fetch_text(f"{api}{sep}ac=list", timeout=7)
        classes = json.loads(class_raw).get("class") or []
    except Exception:
        return None

    # Double-check site content isn't adult-dominated
    sample_types = " ".join(str(it.get("type_name") or "") for it in items[:8])
    if any(b in sample_types for b in ("伦理", "色情", "无码", "有码", "AV", "福利")):
        return None

    # Probe up to 3 latest items with real m3u8 + TS segment download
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

    # Strict gate: at least 2/3 real playable videos with working TS bytes
    if tested == 0 or ok_count < 2:
        return None

    clean_cats = []
    for c in classes:
        cname = str(c.get("type_name") or "").strip()
        if not cname or any(b in cname for b in BLOCKED_CATEGORY_KEYWORDS):
            continue
        if any(g in cname for g in GREATER_CHINA_KEYWORDS):
            clean_cats.append(cname)
    if not clean_cats:
        clean_cats = [
            str(c.get("type_name") or "").strip()
            for c in classes
            if str(c.get("type_name") or "").strip()
            and not any(b in str(c.get("type_name")) for b in BLOCKED_CATEGORY_KEYWORDS)
        ][:14]

    avg_ms = round(sum(times) / len(times))
    # Prefer rich general drama/movie sites over pure anime/short-drama sites for default home
    home_bonus = 0 if any(k in name for k in ("爱奇艺", "iKun", "无尽", "最大", "魔都资源", "樱花")) else 1
    if "动漫" in name:
        home_bonus = 2

    site = {
        "key": re.sub(r"[^a-zA-Z0-9_]", "_", key),
        "name": name,
        "type": 1,
        "api": api,
        "searchable": 1,
        "quickSearch": 1,
        "filterable": 1,
        "categories": clean_cats[:16],
    }
    return (0 if pure_m3u8 else 1, -ok_count, home_bonus, avg_ms, site)


def build_vod_sites(max_sites: int = 10) -> list:
    raw, _ = fetch_text(LUNATV_FULL_URL, timeout=15)
    api_site = (json.loads(raw).get("api_site") or {})
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as pool:
        futs = [pool.submit(probe_vod_site, k, v) for k, v in api_site.items()]
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            if res:
                results.append(res)

    results.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    # Deduplicate by name
    seen_names = set()
    selected = []
    for pure_flag, neg_ok, bonus, avg_ms, site in results:
        if site["name"] in seen_names:
            continue
        seen_names.add(site["name"])
        print(f"  [keep] {site['name']} | pure={pure_flag==0} | ok={-neg_ok}/3 | {avg_ms}ms | {site['api']}")
        selected.append(site)
        if len(selected) >= max_sites:
            break

    print(f"[info] probed {len(api_site)} VOD sources -> {len(results)} playable -> selected {len(selected)}")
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
    if any(k in text for k in ("成人", "福利", "18+", "轮播电影", "购物", "测试")):
        return None
    if source_tag == "hk":
        return "香港频道（备用/海外）"
    if source_tag == "tw":
        return "台湾频道（备用/海外）"
    if source_tag == "mo":
        return "澳门频道（备用/海外）"
    if re.search(r"CCTV|央视|CGTN|中国教育", name, re.IGNORECASE) or "央视" in group:
        return "央视频道"
    if "卫视" in name or "卫视" in group:
        return "各省卫视"
    if any(k in text for k in ("翡翠", "明珠", "凤凰", "TVB", "ViuTV", "香港", "澳视", "澳门", "港澳")):
        return "港澳台（直连优选）"
    if any(k in text for k in ("台湾", "台视", "中视", "华视", "民视", "东森", "中天", "三立", "年代", "纬来", "公视")):
        return "港澳台（直连优选）"
    return None


def cctv_sort_key(item):
    name = item[0]
    m = re.search(r"CCTV[- ]?(\d+)", name, re.IGNORECASE)
    if m:
        return (0, int(m.group(1)), name)
    return (1, 999, name)


def build_live_m3u() -> str:
    buckets = {
        "央视频道": [],
        "各省卫视": [],
        "港澳台（直连优选）": [],
        "香港频道（备用/海外）": [],
        "台湾频道（备用/海外）": [],
        "澳门频道（备用/海外）": [],
    }
    seen_urls = set()

    # Prefer suxuang/myIPTV ipv4 first (higher live accuracy), then vbskycn & iptv-org
    sources = [
        ("main", MYIPTV_IPV4_URL),
        ("main", VBSKYCN_IPV4_URL),
        ("hk", IPTV_ORG_HK_URL),
        ("tw", IPTV_ORG_TW_URL),
        ("mo", IPTV_ORG_MO_URL),
    ]

    for tag, url in sources:
        try:
            text, _ = fetch_text(url, timeout=15)
            for group, name, logo, stream_url in parse_m3u(text):
                if stream_url in seen_urls:
                    continue
                target = classify_channel(group, name, tag)
                if not target:
                    continue
                seen_urls.add(stream_url)
                if not logo:
                    logo = f"https://live.fanmingming.cn/tv/{name}.png"
                buckets[target].append((name, logo, stream_url))
        except Exception as exc:
            print(f"[warn] failed to fetch live source {tag}: {exc}")

    # Put CCTV1..17 in natural order
    buckets["央视频道"].sort(key=cctv_sort_key)

    limits = {
        "央视频道": 140,
        "各省卫视": 140,
        "港澳台（直连优选）": 80,
        "香港频道（备用/海外）": 40,
        "台湾频道（备用/海外）": 50,
        "澳门频道（备用/海外）": 20,
    }

    lines = ['#EXTM3U x-tvg-url="https://epg.112114.xyz/pp.xml"']
    total = 0
    for grp, items in buckets.items():
        for name, logo, stream_url in items[: limits[grp]]:
            safe_name = name.replace('"', "").replace(",", " ")
            lines.append(f'#EXTINF:-1 tvg-name="{safe_name}" tvg-logo="{logo}" group-title="{grp}",{safe_name}')
            lines.append(stream_url)
            total += 1

    print(f"[info] built live.m3u with {total} channels across {len(buckets)} Greater China groups")
    return "\n".join(lines) + "\n"


def build_config(sites: list) -> dict:
    fastly_live = f"https://fastly.jsdelivr.net/gh/{REPO_SLUG}@{BRANCH}/live.m3u"
    gcore_live = f"https://gcore.jsdelivr.net/gh/{REPO_SLUG}@{BRANCH}/live.m3u"
    raw_live = f"https://raw.githubusercontent.com/{REPO_SLUG}/{BRANCH}/live.m3u"

    return {
        "spider": "",
        "wallpaper": "",
        "sites": sites,
        "lives": [
            {
                "name": "大中华区直播（Fastly直连）",
                "type": 0,
                "url": fastly_live,
                "epg": "https://epg.112114.xyz/?ch={name}&date={date}",
                "logo": "https://live.fanmingming.cn/tv/{name}.png",
                "playerType": 2,
            },
            {
                "name": "大中华区直播（Gcore备用）",
                "type": 0,
                "url": gcore_live,
                "epg": "https://epg.112114.xyz/?ch={name}&date={date}",
                "logo": "https://live.fanmingming.cn/tv/{name}.png",
                "playerType": 2,
            },
            {
                "name": "大中华区直播（GitHub直连）",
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
    sites = build_vod_sites(max_sites=10)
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
