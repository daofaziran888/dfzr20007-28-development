# 水域生态治理调度平台

环保专员、检测员和治理队长共同管理水体监测、排污溯源与生态修复，确保每一段水域从监测预警到治理验收全程闭环。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/manual_sampling.py  人工采样工作流接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/manual_sampling.py  空态、人工委托、正式来源与复核交接
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 水体登记 | `water_body` | 水域名录 | 水域名称、水域类型、所属流域 |
| 采样布点 | `sample_point` | 采样点位 | 点位坐标、采样深度、监测指标 |
| 水质检测 | `water_quality` | 检测记录 | 采样日期、pH值、溶解氧 |
| 预警规则 | `alert_rule` | 规则配置 | 指标名称、预警阈值、触发等级 |
| 预警事件 | `alert_event` | 预警通知 | 超标指标、实测数值、所属水域 |
| 排污溯源 | `pollution_src` | 污染源 | 污染源名称、排放口位置、主要污染物 |
| 排放记录 | `discharge_rec` | 排放档案 | 排放时段、排放总量、浓度均值 |
| 督办整改 | `rectify_order` | 督办单 | 污染问题、责任单位、整改期限 |
| 整改进展 | `rectify_prog` | 进展记录 | 对应督办、进展描述、附件材料 |
| 生态修复 | `eco_restore` | 修复项目 | 修复水域、修复方案、植被恢复 |
| 修复验收 | `restore_check` | 验收报告 | 验收日期、水质复测、植被覆盖率 |
| 巡河记录 | `river_patrol` | 巡河日志 | 巡河日期、巡查河段、发现问题 |
| 监测站点 | `monitor_stn` | 站点设备 | 站点名称、设备型号、安装日期 |
| 藻华防控 | `algae_ctrl` | 防控记录 | 爆发水域、藻类密度、打捞数量 |
| 底泥治理 | `sediment` | 清淤工程 | 清淤河段、淤泥厚度、清淤方量 |
| 湿地保护 | `wetland` | 湿地档案 | 湿地名称、湿地面积、保护等级 |
| 执法案件 | `justice_case` | 案件卷宗 | 案由描述、当事人、处罚依据 |
| 公众举报 | `public_report` | 举报记录 | 举报内容、举报人联系、受理日期 |

## 人工采样工作流

监测站点掉线时，当前河段进入“无可用设备”空态；覆盖范围外的在线设备不会把河段
从空态里拉出来。空态原因区分 **设备掉线** 与 **无站点**，回执也会按这两种情况
分别退回。工作流接口在 `/api/biz/manual-sampling`，主要环节：

| 环节 | 接口 | 说明 |
| --- | --- | --- |
| 空态 | `GET /station-availability?segment=西河` | 返回状态、空态原因与覆盖站点 |
| 登记委托 | `POST /commissions` | 检测员取得人工采样委托，仅空态河段可登记 |
| 接单 | `POST /commissions/{id}/accept` | 记录人工委托真正的开始时间 |
| 送检 | `POST /commissions/{id}/deliver` | 人工瓶送抵实验室，收下现场值 |
| 接收 | `POST /commissions/{id}/consume` | 水质检测写入现场值，并提示本时段是否要确认来源 |
| 站点上报 | `POST /station-results` | 设备恢复后上报；回执区分设备掉线、覆盖范围外、无站点 |
| 确认来源 | `POST /results/{id}/adopt` | 同河段同时段仅一份正式结果，其余合格结果转独立参考 |
| 复核 | `POST /results/{id}/recheck` | 按正式来源发起，查是否沿人工委托出船与备用瓶保管 |
| 回执退回 | `POST /receipts/{id}/return` | 保留原委托、最初读数，并给出续测接手人 |
| 事后追溯 | `GET /trace?segment=西河&period=…` | 人工委托开始时间、现场人、站点恢复时点与全部事件 |

示例数据里西河监测站初始为掉线；`POST /stations/4/status` 可模拟 9:55 恢复，
已接单的人工委托会保留开始时间并补记站点恢复时点。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载各模块的业务规则。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
