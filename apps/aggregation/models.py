from django.db import models

from apps.core.models import TimeStampedModel


class DataIngestionTask(TimeStampedModel):
    STATUS_PENDING = "pending"
    STATUS_RUNNING = "running"
    STATUS_DONE = "done"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "待执行"),
        (STATUS_RUNNING, "执行中"),
        (STATUS_DONE, "已完成"),
        (STATUS_FAILED, "失败"),
    ]

    source_name = models.CharField(max_length=100, verbose_name="数据源名称")
    download_url = models.URLField(blank=True, verbose_name="下载地址")
    source_format = models.CharField(max_length=50, verbose_name="源格式")
    target_format = models.CharField(max_length=50, verbose_name="目标格式")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name="状态",
    )

    class Meta:
        verbose_name = "数据汇聚任务"
        verbose_name_plural = verbose_name

    def __str__(self) -> str:
        return f"{self.source_name} ({self.status})"
