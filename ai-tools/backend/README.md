# 后端：数据层 + 服务端渲染 + 只读接口

`ai-tools/` 的前端是纯静态的，但线上真正跑起来还需要三件事：把 1500+ 条工具变成**可被搜索引擎抓到的页面**、
让数据能被脚本重建而不丢人工修正、给第三方（小程序、客户端、Agent）留一组只读接口。这个目录就是这三件事的实现。

代码量很小，一共四个文件，没有数据库、没有 ORM、没有后台管理。

```
backend/
├── app.py            # FastAPI 应用：静态托管 + SEO 路由 + 只读接口
├── store.py          # 数据层：基线 + 覆盖层合并、原子写、stats
├── diff.py           # 版本差异：新增 / 更新 / 下线，产出 diff JSON
├── pages.py          # 服务端渲染：详情页、分类页、sitemap、llms.txt
└── requirements.txt
```

## 跑起来

```bash
cd ai-tools
pip install -r backend/requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8080
```

打开 <http://127.0.0.1:8080/>，和线上是同一套页面。接口文档在 `/api/docs`（FastAPI 自带）。

环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `AITOOLS_SITE` | `https://myaitools.icu` | 站点公网地址，用于 canonical / sitemap 绝对链接 |
| `AITOOLS_SITE_NAME` | `AI精品` | 标题与 JSON-LD 里显示的站点名 |
| `AITOOLS_DATA_DIR` | `./data` | 数据目录，可指向别处 |

## 路由

页面（服务端渲染，带 canonical、OG、JSON-LD 面包屑）：

- `/`  首页，前台 JS 渲染
- `/tools/{分类id}`  分类页，如 `/tools/write`，列出该分类全部工具
- `/tool/{slug}`  工具详情页，1500+ 条工具各占一个 URL
- `/sitemap.xml` `/robots.txt` `/llms.txt`

接口（只读，无鉴权）：

- `GET /api/catalog`  品牌、更新时间、总数、分类
- `GET /api/tools?q=&cat=&tag=&page=1&page_size=30`  检索分页
- `GET /api/tools/{slug}`  单条详情
- `GET /api/stats`  收录量、精选数、有 API 的数量

## 两个设计决定

**为什么详情页要服务端渲染。** 前台是 JS 渲染的瀑布流，爬虫只能看到空壳；1500 个工具等于 1500 个零流量的页面。
`pages.py` 在请求时用数据现拼 HTML，不落盘、不需要构建步骤，改完 JSON 直接生效。slug 用「名称 ascii 化 + 官网 URL
短哈希」生成，并在数据里固化，换链接也不会让旧链接失效。

**为什么要覆盖层。** 数据是每天重建的，人工改过的分类描述、藏掉的工具、置顶的精选，会在下一次重建时被冲掉。
所以基线 `data/ai-tools.json` 只写不读，人工改动落在 `data/overlay.json`，读取时合并，发布时再原子回写基线：

```python
from backend import store

store.merged_catalog()      # 合并视图（页面和接口都走这里）
store.publish_static()      # 合并结果原子回写 data/ai-tools.json，前台刷新即见
store.stats()               # 收录统计
```

覆盖层格式（键是 `域名+path` 的稳定 key，不是自增 id）：

```jsonc
{
  "tools": {
    "chatgpt.com/": { "pk": 1, "r": "改过的推荐语", "status": "published" },
    "some-old-site.com/": { "status": "hidden" }
  },
  "cats": { "write": { "desc": "改写过的分类描述", "order": 2 } },
  "manual_tools": [ { "n": "...", "u": "...", "d": "...", "c": "write", "g": ["免费"] } ]
}
```

## 更新数据

```bash
# 1. 拿到新版数据后，先把上一版留一份
cp data/ai-tools.json /tmp/prev.json

# 2. 重新算差异，前台右上角「本次更新」读的就是它
python -m backend.diff --prev /tmp/prev.json --cur data/ai-tools.json --out data/ai-tools-diff.json

# 3. 重启或等缓存过期（详情页按文件 mtime 自动失效，无需重启）
```

## 生产部署

单机 nginx + uvicorn 足够，1500 条数据是内存里的 JSON，QPS 不是瓶颈。

```bash
# 应用进程（多 worker 时注意数据目录要是同一份）
pip install -r backend/requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8080 --workers 2
```

```ini
# /etc/systemd/system/aitools.service
[Unit]
Description=AI tools static site
After=network.target

[Service]
WorkingDirectory=/srv/ai-tools
Environment=AITOOLS_SITE=https://your-domain.com
ExecStart=/srv/ai-tools/.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8080
Restart=always
User=www-data

[Install]
WantedBy=multi-user.target
```

```nginx
server {
    listen 443 ssl http2;
    server_name your-domain.com;
    root /srv/ai-tools;                # 静态文件由 nginx 直接吐，省一次转发

    location ~ ^/(assets|data)/ { try_files $uri =404; expires 7d; }
    location / { proxy_pass http://127.0.0.1:8080; proxy_set_header Host $host; }
}
```

上线后检查三处：`/sitemap.xml` 里 URL 数量应等于「1 + 分类数 + 工具数」；随便点开一个 `/tool/xxx` 看源码里有没有
`<title>` 和 JSON-LD；把 sitemap 提交到 Google Search Console / Bing 站长平台。

## 关于脱敏

这份后端来自线上生产代码，发布前做了删减：去掉了后台管理路由与鉴权、审计日志、发布脚本里的服务器绝对路径、
站点验证 meta、以及所有第三方统计与广告相关代码。剩下的部分只读不写，跑起来不会修改任何外部资源。

## 许可

可自由参考与二次开发。工具数据版权归各工具厂商所有。