from django.http import JsonResponse


def overview(request):
    return JsonResponse(
        {
            "domain": "operations",
            "capabilities": [
                "可阅读",
                "易理解",
                "好使用",
                "有价值",
                "价值挖掘",
                "模式创新",
            ],
        }
    )
