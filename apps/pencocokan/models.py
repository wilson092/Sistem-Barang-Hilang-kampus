from django.conf import settings
from django.db import models
from django.db.models import Q


class Pencocokan(models.Model):
    """Hubungan manual antara laporan kehilangan dan barang temuan (FR-11 s.d. FR-14).

    Riwayat pencocokan tetap disimpan ketika dibatalkan agar Security dapat
    melakukan pencocokan ulang saat ada barang temuan baru.
    """

    class Status(models.TextChoices):
        AKTIF = "aktif", "Aktif"
        DIBATALKAN = "dibatalkan", "Dibatalkan"

    laporan = models.ForeignKey(
        "laporan.LaporanKehilangan",
        on_delete=models.PROTECT,
        related_name="pencocokan",
    )
    barang = models.ForeignKey(
        "temuan.BarangTemuan",
        on_delete=models.PROTECT,
        related_name="pencocokan",
    )
    dicocokkan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pencocokan_dilakukan",
    )
    catatan = models.TextField("Catatan pencocokan", max_length=500, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AKTIF,
        db_index=True,
    )
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    dibatalkan_pada = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "pencocokan"
        ordering = ["-dibuat_pada"]
        verbose_name = "pencocokan"
        verbose_name_plural = "pencocokan"
        constraints = [
            models.UniqueConstraint(
                fields=["laporan"],
                condition=Q(status="aktif"),
                name="satu_pencocokan_aktif_per_laporan",
            ),
            models.UniqueConstraint(
                fields=["barang"],
                condition=Q(status="aktif"),
                name="satu_pencocokan_aktif_per_barang",
            ),
        ]

    def __str__(self):
        return f"{self.laporan.nama_barang} ↔ {self.barang.nama_barang}"
