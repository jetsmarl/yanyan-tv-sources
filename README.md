# 恩言影视 · 公开片源订阅仓库

面向大中华区（大陆 / 香港 / 台湾）电影、电视剧点播与电视直播的自动清洗订阅配置，配合「恩言影视」使用。

- **点播与直播聚合配置**：`config.json`（苹果CMS V10 JSON 标准接口，已过滤成人分类，内置国内 DoH 与 M3U8 去广告规则）
- **电视直播列表**：`live.m3u`（央视 / 各省卫视 / 港澳台优选与备用分组 + EPG 节目单 + 台标）
- **自动更新**：每日凌晨 04:00（北京时间）通过 GitHub Actions 自动探活清洗并推送

## 大陆直连订阅地址（多路容灾）
1. Fastly 节点：`https://fastly.jsdelivr.net/gh/jetsmarl-droid/yanyan-tv-sources@main/config.json`
2. Gcore 节点：`https://gcore.jsdelivr.net/gh/jetsmarl-droid/yanyan-tv-sources@main/config.json`
3. GitHub Raw：`https://raw.githubusercontent.com/jetsmarl-droid/yanyan-tv-sources/main/config.json`
