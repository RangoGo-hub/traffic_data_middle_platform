from django.http import JsonResponse


def overview(request):
    return JsonResponse(
        {
            "domain": "service_center",
            "capabilities": [
                "数据资产门户",
                "查询服务",
                "分析服务",
                "推荐服务",
                "圈人服务",
                "数据大屏",
                "数据报表",
                "智能应用",
            ],
        }
    )
