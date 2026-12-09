# AI 工具库 · 前端 + 后端

[myaitools.icu](https://myaitools.icu/ai-tools) 「AI 工具库」的实现与脱敏后的数据快照。
前端是一个 HTML + 一份 JSON + 三个 CSS，没有框架、没有构建步骤；后端是四个 Python 文件，
负责服务端渲染 1500+ 个详情页和一组只读接口。

- **1488 个工具**，按 14 个场景分类（对话、写作、图像、视频、办公、编程、智能体…）
- 支持关键词搜索、分类 / 子分类筛选、免费 / 国产 / 海外 / 有 API 标签过滤
- 数据自带「本次更新新增」diff，页面右上角可以展开看当天变了什么
- 后端为每条工具、每个分类生成独立的可索引页面，并输出 sitemap / llms.txt

## 本地跑起来

只看前端（不装依赖）：

```bash
cd ai-tools
python -m http.server 8000
# 浏览器打开 http://localhost:8000/
```

连后端一起跑（能访问 `/tool/<slug>`、`/tools/<分类>`、`/api/*`）：

```bash
cd ai-tools
pip install -r backend/requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8080
# 浏览器打开 http://localhost:8080/
```

> 直接双击 `index.html` 打不开数据：`file://` 协议下浏览器会拦掉 fetch 本地 JSON，页面会给出提示。

## 目录

```
ai-tools/
├── index.html              # 页面本体（HTML + CSS + 原生 JS，全部内联在页面里）
├── assets/
│   ├── styles.css          # 基础排版与组件样式
│   ├── shell.css           # 外层容器 / 布局变量
│   ├── theme.css           # 主题色板
│   └── theme.js            # 主题记忆（localStorage，只保留本地逻辑）
├── data/
│   ├── ai-tools.json       # 工具库数据
│   └── ai-tools-diff.json  # 最近一次更新的新增 / 变动明细
└── scripts/
    ├── sanitize.py         # 把线上页面 + 数据清洗成本仓库这套静态文件
    ├── resolve_links.py    # 把第三方导航站 / 分销短链解析回工具官网
    └── link_overrides.json # 解析结果（原链接 → 官网），构建时套用

backend/
├── app.py            # FastAPI：静态托管 + SEO 路由 + 只读接口
├── store.py          # 数据层：基线 + 覆盖层合并、原子写
├── diff.py           # 版本差异，产出 ai-tools-diff.json
├── pages.py          # 服务端渲染：详情页 / 分类页 / sitemap / llms.txt
└── README.md         # 部署指南（systemd + nginx）与设计说明
```

后端怎么部署、覆盖层怎么用、接口有哪些，见 [backend/README.md](backend/README.md)。

## 数据结构

```jsonc
{
  "brand": "AI精品",
  "updated": "2026-12-01",
  "total": 1488,
  "cats": [
    { "id": "chat", "name": "对话助手", "ico": "✦", "desc": "开箱即用的对话框…", "count": 69 }
  ],
  "tools": [
    {
      "n": "ElevenLabs",              // 名称
      "u": "https://elevenlabs.io/",  // 官网
      "d": "AI文本转语音，支持包含中文在内的29种语言",  // 一句话介绍
      "c": "audio",                   // 分类 id，对应 cats[].id
      "g": ["免费", "国产"],           // 标签：免费 / 国产 / 海外 / 有 API
      "pk": 1,                        // 主编精选
      "r": "音色克隆，口播不用再录十遍", // 推荐语
      "slug": "elevenlabs-965a84e3"   // 稳定标识
    }
  ]
}
```

## 关于脱敏

原始数据是从线上站点直接导出的，里面混着一批**带个人归属的推广链接**。这份快照做了三层处理，
规则都写在 `scripts/sanitize.py` 里，可以复现：

1. **删推广参数**：`inviteCode` / `invitationCode` / `icode` / `userCode` / `channelCode` /
   `share_token` / `regFrom` / `dutoken` / `sub_track` / `utm_*` / `cg_click_id` 等 40 多个参数名，
   连值里带 `aibot`、`aigj` 这类渠道标记的一并清掉。
2. **还原真实的官网地址**：`*.cgref.cn`、`cgaff.link` 这类分销跳转链和 `ai-bot.cn` 详情页链接，
   逐个解析到工具自己的官网（`scripts/link_overrides.json` 里 79 条记录，可用 `resolve_links.py` 重建）。
3. **剔除无法确认的**：少数条目解析不出官网，宁可不收录，也没有把中转页留在库里。共剔除 23 条。

仓库里不含任何密钥、Cookie、后台地址、统计代码或账号信息；页面也去掉了原站的登录、访客统计与广告脚本，
以及 Google Fonts 外链，断网打开除了工具链接本身不会有任何外部请求。

## 数据来源与声明

工具信息按公开资料整理并逐条改写，链接指向各工具官网；商标与产品版权归各自公司所有。
这份快照仅用于展示页面实现与数据结构，工具收录以线上站点为准。

页面样式与脚本来自本人在 [myaitools.icu](https://myaitools.icu/) 的生产站点，可自由参考。