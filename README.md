# 非遗文化传承保护平台

非遗传承人、保护单位和专家协作管理非遗项目申报、传承人认定、技艺记录、文化活动组织和濒危等级评估，确保每项非遗技艺得到系统性记录与活态传承。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/TourDispatchView.vue   巡演签派清册专用工作台（导入预览/同场办结）
│   ├── src/data/modules.ts              19个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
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
| 非遗项目 | `heritage_item` | 项目档案 | 项目名称、所属类别、申报地区 |
| 传承人名录 | `inheritor` | 传承人 | 姓名、代表技艺、传承谱系 |
| 技艺实录 | `skill_record` | 记录影像 | 关联项目、记录日期、记录形式 |
| 传习所 | `workshop` | 传习场所 | 场所名称、依托单位、学员容量 |
| 授徒记录 | `training` | 授徒台账 | 师傅姓名、徒弟姓名、传授技艺 |
| 展演活动 | `exhibition` | 活动方案 | 活动名称、展演形式、举办时间 |
| 巡演签派清册 | `tour_dispatch` | 签派场次 | 行程文件行号、举办时间、重复场次、出处、承接结论 |
| 田野调查 | `survey` | 调查报告 | 调查地点、调查对象、发现内容 |
| 濒危评估 | `endangerment` | 评估档案 | 评估项目、濒危等级、评估依据 |
| 专项经费 | `funding` | 经费拨付 | 拨款项目、拨付金额、用途说明 |
| 专家评审 | `audit` | 评审意见 | 评审项目、评审专家、评审结论 |
| 文献档案 | `documentation` | 文献条目 | 文献标题、文献类型、索引编号 |
| 修复保护 | `restoration` | 修复记录 | 修复对象、病害描述、修复方案 |
| 文创开发 | `product_dev` | 产品档案 | 产品名称、融入技艺、设计稿号 |
| 民俗节庆 | `festival` | 节庆安排 | 节庆名称、举办地点、时间安排 |
| 数字档案 | `digital_archive` | 数字化 | 源文件、格式转换、分辨率 |
| 合作交流 | `cooperation` | 合作协议 | 合作方、合作内容、签署日期 |
| 知识产权 | `rights` | 产权登记 | 权利类型、登记号、权利人 |
| 年度报告 | `annual_report` | 年报档案 | 报告年度、完成事项、资金使用 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 巡演签派清册（`tour_dispatch`）

巡演统筹从合作方行程文件（CSV/JSON 文本或结构化行）导入一组场次，合作交流逐场确认承接。
专用接口（同时保留 `/api/tour_roster` 等别名 key 分派到同一清册）：

- `POST /api/tour_dispatch/import/preview`：导入预览，逐行返回 `文件行号`、`举办时间`、
  `时间合法`、`重复场次`、`符合合作范围` 与原申请匹配；非法时间保留原行号。
- `POST /api/tour_dispatch/import`：确认导入并 upsert；同一文件+行号（或同文件同场次同时间、
  同出处）再导入时识别原申请；已送签/办结行保留原时间与接收方。
- `POST /api/tour_dispatch/{id}/dispatch`（或通用动作 `送签`）：合法行送合作方签派。
- `POST /api/tour_dispatch/{id}/accept`，body `{"resolution":"original"|"rescheduled"}`
  （或通用动作 `原地办结` / `改期办结` / `确认承接`）：同场只能在一个日期签派；
  采纳行分别进入 `原地办结`（统筹继续原场地搭建）或 `改期办结`（合作方依新场次安排运输），
  同场另一行转 `未签` 并写入实际原因与原行号，两张行程的出处始终保留。
- `POST /api/tour_dispatch/{id}/correct-time`（或动作 `更正时间` + `remark`）：更正非法时间，
  原文件行号与出处不变。
- `GET /api/tour_dispatch/session-groups`：按场次分组，返回 `continue_original_setup`
  与搭建决定；`GET /api/tour_dispatch/valid-sessions`：合作协议可领用的合法场次。
- `POST /api/cooperation/{id}/requisition` 或合作协议 `values.清册场次ID`（也兼容
  `tour_dispatch_id` 等命名）：签订协议（动作 `签订协议`）时校验并领用一条合法场次，
  清册行回写 `领用协议ID/编号`；不带清册引用的普通合作协议保持原流程。

前端入口：侧边栏「巡演签派清册」→ `/tour_dispatch`（`TourDispatchView.vue`），
合作交流登记弹窗中的「清册场次ID」下拉直接来自合法场次清单。

