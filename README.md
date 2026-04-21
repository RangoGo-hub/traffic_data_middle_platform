# 交通数据中台 Django 项目

## 项目结构

- `config/`: Django 配置入口，按 `base/dev/prod` 拆分环境配置。
- `apps/core`: 公共入口、健康检查、基础抽象模型。
- `apps/aggregation`: 汇聚整合子项目。
- `apps/processing`: 提纯加工子项目。
- `apps/service_center`: 服务可视化子项目。
- `apps/operations`: 价值变现子项目。
- `libs/common`: 跨子项目共享的轻量公共库。

## 快速开始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

默认使用 `config.settings.dev`，生产环境可切换到 `config.settings.prod`。
