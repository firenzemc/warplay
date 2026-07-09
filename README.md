# warplay

战役势态可视化引擎：在现代地形图上按时间回放战役中各作战单位的运动、
状态变化与主要战斗。系统层（引擎）与文件层（战役数据）分离——引擎不含
任何具体战争知识，渲染的一切都来自 `data/scenarios/` 下的标准化 JSON
战役文件，便于用 AI 从史料批量转换生成新战役。

首个内置战役：**淮海战役**（1948-11-06 ~ 1949-01-10），三阶段、15 个
作战单位、14 个主要事件，数据整理自大陆公开战史文献。

## 功能

- OpenTopoMap 地形底图（可切换 OSM 标准图）
- 时间轴播放/拖动，单位位置按日插值，移动轨迹回放
- 简化 APP-6 风格单位符号（阵营色、级别符号、番号），被围/被歼状态呈现
- 战斗事件按时间浮现（活动中脉冲高亮），点击查看经过与战果
- 侧栏战斗/事件检索，阶段带与阶段提示
- 多战役：下拉切换，`?scenario=<id>` 直达

## 运行

```bash
uv run --with-requirements requirements.txt uvicorn app.main:app --port 8080
# 测试
uv run --with-requirements requirements.txt --with pytest --with httpx pytest -q
```

或 Docker：`docker build -t warplay . && docker run -p 8080:8080 warplay`

## API

- `GET /health`
- `GET /api/scenarios` — 战役列表（元数据）
- `GET /api/scenarios/{id}` — 完整战役文件
- `GET /api/search?q=` — 跨战役检索战斗/单位

## 新增战役

按 [docs/SCENARIO_FORMAT.md](docs/SCENARIO_FORMAT.md) 编写一个 JSON 文件放入
`data/scenarios/`，跑一遍 `pytest`（会校验格式、日期序、引用完整性）即可上线。

## 部署

vinyard real-project class：`vinyard.toml`（route=port, 42090），
`POST /api/deploy` 即可。
