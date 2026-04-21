from django.db import models

from apps.core.models import TimeStampedModel


class DataPipeline(TimeStampedModel):
    LAYER_ODS = "ODS"
    LAYER_DW = "DW"
    LAYER_TDM = "TDM"
    LAYER_ADS = "ADS"

    LAYER_CHOICES = [
        (LAYER_ODS, "贴源数据 ODS"),
        (LAYER_DW, "统一数仓 DW"),
        (LAYER_TDM, "标签数据 TDM"),
        (LAYER_ADS, "应用数据 ADS"),
    ]

    name = models.CharField(max_length=100, verbose_name="流程名称")
    layer = models.CharField(max_length=10, choices=LAYER_CHOICES, verbose_name="所属层级")
    description = models.TextField(blank=True, verbose_name="说明")

    class Meta:
        verbose_name = "数据处理流程"
        verbose_name_plural = verbose_name

    def __str__(self) -> str:
        return f"{self.name} [{self.layer}]"
