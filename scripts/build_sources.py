#!/usr/bin/env python3
"""Daily builder for yanyan-tv-sources: generates clean Greater China config.json & live.m3u."""

import concurrent.futures
import json
import os
import re
import time
import urllib.error
import urllib.request

REPO_SLUG = os.environ.get("REPO_SLUG", "jetsmarl-droid/yanyan-tv-sources")
BRANCH = os.environ.get("REPO_BRANCH", "main")
USER_AGENT = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/126.0.0.0 Mobile Safari/537.36"

LUNATV_JINGJIAN_URL = "https://raw.githubusercontent.com/hafrey1/LunaTV-config/main/jingjian.json"
VBSKYCN_IPV4_URL = "https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u"
IPTV_ORG_HK_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/hk.m3u"
IPTV_ORG_TW_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u"
IPTV_ORG_MO_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/mo.m3u"

# Priority mainland/Greater China friendly sources (clean, fast CDN)
PREFERRED_KEYS = [
    "ffzyapi.com",
    "cj.lzcaiji.com",
    "bfzy.tv",
    "jszyapi.com",
    "dbzy.tv",
    "iqiyizyapi.com",
    "wolongzyw.com",
    "360zy.com",
    "www.maoyanzy.com",
    "api.guangsuapi.com",
    "dyttzyapi.com",
    "ikunzy.com",
    "mtzy.me",
    "www.moduzy.net",
]

# Block adult / unethical / irrelevant categories to keep family-safe
BLOCKED_CATEGORY_KEYWORDS = (
    "伦理", "福利", "里番", "色情", "成人", "写真", "理论", "午夜", "情色", "三级",
    "日韩无码", "欧美无码", "主播", "解说", "体育赛事", "足球", "篮球", "短剧"
)

# Prefer Greater China + general movie/TV categories
GREATER_CHINA_KEYWORDS = (
    "电影", "片", "国产", "大陆", "内地", "香港", "港剧", "台湾", "台剧",
    "华语", "中国", "卫视", "综艺", "动漫", "纪录"
)

M3U8_AD_RULES = [
    {"name": "非凡去广告", "hosts": ["vip.ffzy", "hd.ffzy", "super.ffzy"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.666667,[\\s\\S]*?#EXT-X-DISCONTINUITY", "#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.400000,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "量子去广告", "hosts": ["vip.lz", "hd.lz", "v.cdnlz"], "regex": ["18.5333", "#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:6\\.433333,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "暴风去广告", "hosts": ["bfzy", "s5.bfzycdn"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:3,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "极速去广告", "hosts": ["jszy", "v.jszy"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:5\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
    {"name": "通用切片广告过滤", "hosts": ["suonizy", "ikunzy", "dbzy", "wolong"], "regex": ["#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:7\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY", "#EXT-X-DISCONTINUITY\\r*\\n*#EXTINF:15\\.[0-9]+,[\\s\\S]*?#EXT-X-DISCONTINUITY"]},
]


def fetch_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def probe_vod_site(key: str, meta: dict):
    api = (meta.get("api") or "").strip().rstrip("/")
    name = re.sub(r"^[🎬🔥⭐️\-\s]+|[🎬🔥⭐️\-\s]+$", "", meta.get("name") or key)
    if not api:
        return None
    sep = "&" if "?" in api else "?"
    test_url = f"{api}{sep}ac=list"
    start = time.monotonic()
    try:
        raw = fetch_text(test_url, timeout=8)
        data = json.loads(raw)
        classes = data.get("class") or []
        if not isinstance(classes, list) or len(classes) < 2:
            return None
        elapsed = round((time.monotonic() - start) * 1000)
        clean_cats = []
        for c in classes:
            cname = str(c.get("type_name") or "").strip()
            if not cname:
                continue
            if any(b in cname for b in BLOCKED_CATEGORY_KEYWORDS):
                continue
            if any(g in cname for g in GREATER_CHINA_KEYWORDS):
                clean_cats.append(cname)
        if not clean_cats:
            clean_cats = [
                str(c.get("type_name")).strip()
                for c in classes
                if str(c.get("type_name") or "").strip()
                and not any(b in str(c.get("type_name")) for b in BLOCKED_CATEGORY_KEYWORDS)
            ][:12]
        # Prefer HTTPS for Android cleartext safety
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
        priority = PREFERRED_KEYS.index(key) if key in PREFERRED_KEYS else 999
        return (priority, elapsed, site)
    except Exception:
        return None


def build_vod_sites(max_sites: int = 10) -> list:
    try:
        data = json.loads(fetch_text(LUNATV_JINGJIAN_URL, timeout=15))
        api_site = data.get("api_site") or {}
    except Exception as exc:
        print(f"[warn] failed to fetch upstream LunaTV config: {exc}")
        api_site = {}

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(probe_vod_site, k, v) for k, v in api_site.items()]
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            if res:
                results.append(res)

    results.sort(key=lambda item: (item[0], item[1]))
    selected = [item[2] for item in results[:max_sites]]
    print(f"[info] probed {len(api_site)} VOD sources -> {len(results)} alive -> selected {len(selected)}")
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
            # Extract channel name & group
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
    if any(k in text for k in ("成人", "福利", "18+", "轮播电影")):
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

    sources = [
        ("main", VBSKYCN_IPV4_URL),
        ("hk", IPTV_ORG_HK_URL),
        ("tw", IPTV_ORG_TW_URL),
        ("mo", IPTV_ORG_MO_URL),
    ]

    for tag, url in sources:
        try:
            text = fetch_text(url, timeout=15)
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

    # Keep playlist lean and fast to parse on mobile/TV
    limits = {
        "央视频道": 120,
        "各省卫视": 120,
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
        raise SystemExit("No alive VOD sources found; keeping previous files.")

    live_m3u = build_live_m3u()
    config = build_config(sites)

    with open(os.path.join(root, "live.m3u"), "w", encoding="utf-8") as f:
        f.write(live_m3u)
    with open(os.path.join(root, "config.json"), "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("[done] wrote config.json and live.m3u")


if __name__ == "__main__":
    main()
