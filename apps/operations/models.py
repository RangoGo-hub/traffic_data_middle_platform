from django.db import models

from apps.core.models import TimeStampedModel


class OperationInsight(TimeStampedModel):
    title = models.CharField(max_length=100, verbose_name="主题")
    summary = models.TextField(verbose_name="摘要")
    value_score = models.PositiveIntegerField(default=0, verbose_name="价值评分")

    class Meta:
        verbose_name = "运营洞察"
        verbose_name_plural = verbose_name

    def __str__(self) -> str:
        return self.title
