# Cloudflare 部署

公共站点 <https://warplay.maximizedchaos.com> 跑在 Cloudflare Workers 上。
内网 vinyard 部署（Docker + FastAPI，port 42090）保持不变，两者同源同数据。

## 为什么是"预渲染 + 薄 Worker"

warplay 的每个 API 端点都是仓库内静态数据的**纯函数**——没有数据库、没有
写入、没有用户态。因此构建期直接调用 FastAPI 处理函数，把全部响应导成静态
文件（`tools/deploy/export_static.py`），边缘只需一个薄路由。

这样**Python 仍是唯一真相源**：没有第二套查询逻辑需要同步维护。Worker
只负责文件系统表达不了的两件事——查询串端点与自由文本检索：

| 端点 | 边缘处理 |
| --- | --- |
| `/api/chronicle/oob?date=X` | 映射到预渲染的 `/api/chronicle/oob/X.json`（逐日一份，1,727 天） |
| `/api/search?q=X` | 对预建 `search-index.json` 做子串扫描（与 `app/main.py` 同算法，10 行） |
| 其余 `/api/*`、`/health` | 去扩展名映射到导出的 `.json` |
| 页面与 `/static/*` | 直接由静态资源服务 |

所有 URL 与响应结构与 FastAPI 完全一致，**前端零改动**。

## 构建与部署

```bash
npm install            # 首次
npm run build          # 导出 dist/（约 2,200 文件 / 20 MB）
npm run dev            # 本地 http://localhost:8788 预览，无需凭据
npm run deploy         # 构建并发布到 Cloudflare
```

`dist/` 是构建产物，已 gitignore；数据变更后重跑 `npm run build` 再 deploy。

## 凭据

`wrangler deploy` 需要以下之一：

- `wrangler login`（浏览器 OAuth，交互式）
- 环境变量 `CLOUDFLARE_API_TOKEN`——在 Cloudflare 控制台
  My Profile → API Tokens → 用 **Edit Cloudflare Workers** 模板创建，
  权限需含 Workers Scripts:Edit、Workers Routes:Edit、
  以及 maximizedchaos.com 的 Zone:Read + DNS:Edit（自定义域绑定用）

## 域名

`wrangler.jsonc` 里以 `custom_domain` 方式绑定 `warplay.maximizedchaos.com`。
maximizedchaos.com 的 NS 已托管在 Cloudflare，首次 deploy 时 wrangler 会自动
创建所需 DNS 记录并签发证书，无需手工加 CNAME。

## 等价性验证

改动 Worker 或导出器后，本地起两个服务对拍：

```bash
uv run --with-requirements requirements.txt uvicorn app.main:app --port 8099 &
npm run dev &
# 逐端点比对（JSON 语义，非字节——Worker 输出为紧凑格式）
```

已验证一致：`/health`、`/api/scenarios`、`/api/scenarios/{id}`、
`/api/chronicle/{units,graph,people,orders}`、`units/{id}`、`people/{name}`、
`oob?date=`、`search?q=`、三个页面路由与 `/static/*`；
错误分支 404（未知场景/越界日期）与 422（坏日期格式）同样对齐。

## 注意

页面必须导出为**扁平** `chronicle.html` / `credits.html`，不能用
`chronicle/index.html`——后者会让 `/chronicle` 307 跳到 `/chronicle/`，
使前端的相对 URL `api/…` 变成 `/chronicle/api/…` 而全线 404。
