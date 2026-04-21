# 交通数据中台项目原型说明

## 1. 项目目标

本项目根据 `requirement.md` 初始化为一个 Django 单仓项目原型，目标是把交通数据中台拆分为清晰的子域，先打通：

- 一个可访问的前端首页原型
- 四个业务域的基础入口
- 基础后台与健康检查入口
- 可持续演进的目录与配置结构

当前原型重点是“结构清晰、可继续开发”，不是一次性做完全部业务逻辑。

## 2. 项目目录结构

```text
traffic_data_middl_eplatform/
├── manage.py
├── requirements.txt
├── requirement.md
├── README.md
├── PROJECT_PROTOTYPE.md
├── config/
│   ├── urls.py
│   ├── asgi.py
│   ├── wsgi.py
│   └── settings/
│       ├── base.py
│       ├── dev.py
│       └── prod.py
├── apps/
│   ├── core/
│   ├── aggregation/
│   ├── processing/
│   ├── service_center/
│   └── operations/
├── libs/
│   └── common/
├── templates/
│   └── core/
│       └── index.html
└── static/
    └── core/
        ├── css/index.css
        └── js/index.js
```

## 3. 子项目拆分说明

### 3.1 `apps/core`

公共基础应用，职责如下：

- 首页模板渲染
- 健康检查接口
- 公共抽象模型 `TimeStampedModel`
- 项目级基础路由入口

这是整个项目的“基础层”，不承载具体业务域逻辑。

### 3.2 `apps/aggregation`

对应需求中的“汇聚整合”，当前原型预留：

- 数据下载任务模型 `DataIngestionTask`
- 汇聚整合概览接口 `/api/aggregation/`

后续可继续扩展为下载调度、数据源配置、文件落库、格式转换等模块。

### 3.3 `apps/processing`

对应需求中的“提纯加工”，当前原型预留：

- 数据加工流程模型 `DataPipeline`
- 加工概览接口 `/api/processing/`

后续建议围绕 ODS、DW、TDM、ADS 分层继续拆分服务和作业模型。

### 3.4 `apps/service_center`

对应需求中的“服务可视化”，当前原型预留：

- 服务目录模型 `ServiceCatalog`
- 服务概览接口 `/api/service/`

后续可扩展为资产门户、查询服务、分析服务、大屏配置等模块。

### 3.5 `apps/operations`

对应需求中的“价值变现”，当前原型预留：

- 运营洞察模型 `OperationInsight`
- 运营概览接口 `/api/operations/`

后续可承载价值评分、使用统计、运营策略等能力。

## 4. 前端原型说明

首页地址：`/`

当前首页使用 Django Template 直接渲染，包含：

- 项目主视觉区
- 原型指标卡片
- 四大业务域卡片
- 架构流转时间线
- 管理后台与健康检查入口

对应文件：

- 页面模板：[templates/core/index.html](/Users/rango/project/traffic_data_middl_eplatform/templates/core/index.html)
- 页面样式：[static/core/css/index.css](/Users/rango/project/traffic_data_middl_eplatform/static/core/css/index.css)
- 页面交互：[static/core/js/index.js](/Users/rango/project/traffic_data_middl_eplatform/static/core/js/index.js)

## 5. 重点代码说明

### 5.1 配置入口

文件：[config/settings/base.py](/Users/rango/project/traffic_data_middl_eplatform/config/settings/base.py)

作用：

- 统一 Django 基础配置
- 注册所有子应用
- 设置模板目录与静态资源目录
- 默认使用 SQLite 作为原型数据库

这里已经支持 `.env` 配置覆盖，后续切 PostgreSQL、Redis、消息队列时可以从这里继续扩展。

### 5.2 路由总入口

文件：[config/urls.py](/Users/rango/project/traffic_data_middl_eplatform/config/urls.py)

作用：

- `admin/` 对应 Django 后台
- `/` 对应首页
- `/api/aggregation/`、`/api/processing/`、`/api/service/`、`/api/operations/` 对应四个子域接口

这保证了后续业务扩展时路由层次仍然清晰。

### 5.3 首页视图

文件：[apps/core/views.py](/Users/rango/project/traffic_data_middl_eplatform/apps/core/views.py)

作用：

- 组装首页展示数据
- 渲染 `core/index.html`
- 提供 `/health/` 健康检查接口

这里把首页需要的数据集中放在 Python 侧，模板只负责展示，避免页面层堆太多业务判断。

### 5.4 跨模块共享数据

文件：[libs/common/project_structure.py](/Users/rango/project/traffic_data_middl_eplatform/libs/common/project_structure.py)

作用：

- 定义四个业务域的展示元数据
- 为首页卡片、接口返回、后续导航配置提供统一数据源

这类文件适合继续沉淀“模块描述、菜单、权限码、状态定义”等共享常量。

### 5.5 核心基础模型

文件：[apps/core/models.py](/Users/rango/project/traffic_data_middl_eplatform/apps/core/models.py)

作用：

- 提供统一的创建时间、更新时间字段抽象

四个业务域模型已经基于这个抽象扩展，能减少重复字段定义。

## 6. 当前原型已经具备的能力

- Django 项目基础结构已建立
- 四个业务子应用已拆分
- 首页模板可承载前端页面
- 静态资源目录已接入
- 健康检查接口已提供
- 各业务域概览接口已提供
- 后台注册了示例模型

## 7. 当前还未完成的部分

以下内容还只是预留结构，没有完整业务实现：

- 实际数据采集任务调度
- ETL 作业执行与监控
- 用户登录、权限、组织体系
- 图表大屏和报表引擎
- 真实服务查询与推荐逻辑
- 运营统计与埋点分析

## 8. 本地启动方式

```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py runserver
```

启动后访问：

- 首页：`http://127.0.0.1:8000/`
- 健康检查：`http://127.0.0.1:8000/health/`
- 管理后台：`http://127.0.0.1:8000/admin/`

## 9. 建议的下一步

- 引入 Django REST framework，正式建设 API 层
- 为四个子域补 service / repository / schema 分层
- 增加首页图表与模拟数据
- 补充登录认证、权限和菜单体系
- 将 SQLite 原型切换到 PostgreSQL
- 补单元测试与基础 CI
