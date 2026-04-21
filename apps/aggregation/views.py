from django.http import JsonResponse


def overview(request):
    return JsonResponse(
        {
            "domain": "aggregation",
            "capabilities": ["数据下载", "格式转换", "数据存储"],
        }
    )
