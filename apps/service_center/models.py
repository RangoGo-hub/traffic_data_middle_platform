from django.db import models

from apps.core.models import TimeStampedModel


class ServiceCatalog(TimeStampedModel):
    SERVICE_QUERY = "query"
    SERVICE_ANALYSIS = "analysis"
    SERVICE_RECOMMEND = "recommend"
    SERVICE_AUDIENCE = "audience"

    SERVICE_CHOICES = [
        (SERVICE_QUERY, "查询服务"),
        (SERVICE_ANALYSIS, "分析服务"),
        (SERVICE_RECOMMEND, "推荐服务"),
        (SERVICE_AUDIENCE, "圈人服务"),
    ]

    name = models.CharField(max_length=100, verbose_name="服务名称")
    service_type = models.CharField(
        max_length=20,
        choices=SERVICE_CHOICES,
        verbose_name="服务类型",
    )
    description = models.TextField(blank=True, verbose_name="描述")
    enabled = models.BooleanField(default=True, verbose_name="是否启用")

    class Meta:
        verbose_name = "服务目录"
        verbose_name_plural = verbose_name

    def __str__(self) -> str:
        return self.name
