from django.http import JsonResponse
from django.shortcuts import render

from libs.common.project_structure import PROJECT_MODULES


def index(request):
    context = {
        "project_name": "交通数据中台",
        "project_code": "traffic_data_middle_platform",
        "hero_metrics": [
            {"label": "核心域", "value": "4", "note": "与需求文档一致"},
            {"label": "原型页面", "value": "1", "note": "Django 模板直出"},
            {"label": "业务接口", "value": "4", "note": "各域概览 API"},
            {"label": "数据分层", "value": "ODS-DW-TDM-ADS", "note": "加工链路"},
        ],
        "timeline": [
            {"phase": "汇聚整合", "summary": "先接入数据源并沉淀原始数据。"},
            {"phase": "提纯加工", "summary": "建立统一加工标准与数仓分层。"},
            {"phase": "服务可视化", "summary": "对外提供门户、分析与可视化能力。"},
            {"phase": "价值变现", "summary": "通过运营和洞察实现业务闭环。"},
        ],
        "modules": PROJECT_MODULES,
    }
    return render(request, "core/index.html", context)


def health(request):
    return JsonResponse({"status": "ok"})
