from django.conf import settings
from django.db import models
from django.db.models import Q


class Klaim(models.Model):
    """Klaim kepemilikan atas barang temuan yang sudah dicocokkan (FR-15 s.d. FR-19).

    Klaim yang ditolak tetap disimpan sebagai riwayat, sehingga mahasiswa dapat
    mengajukan klaim ulang tanpa kehilangan catatan verifikasi sebelumnya.
    """

    class Status(models.TextChoices):
        DIAJUKAN = "diajukan", "Diajukan"
        DISETUJUI = "disetujui", "Disetujui"
        DITOLAK = "ditolak", "Ditolak"
        DISERAHKAN = "diserahkan", "Diserahkan"

    class HasilVerifikasi(models.TextChoices):
        SESUAI = "sesuai", "Sesuai"
        TIDAK_SESUAI = "tidak_sesuai", "Tidak sesuai"

    laporan = models.ForeignKey(
        "laporan.LaporanKehilangan",
        on_delete=models.PROTECT,
        related_name="klaim",
    )
    barang = models.ForeignKey(
        "temuan.BarangTemuan",
        on_delete=models.PROTECT,
        related_name="klaim",
    )
    pencocokan = models.ForeignKey(
        "pencocokan.Pencocokan",
        on_delete=models.PROTECT,
        related_name="klaim",
    )
    pemohon = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="klaim_diajukan",
    )
    bukti_kepemilikan = models.TextField("Bukti kepemilikan", max_length=1000)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DIAJUKAN,
        db_index=True,
    )

    hasil_verifikasi = models.CharField(
        max_length=20,
        choices=HasilVerifikasi.choices,
        blank=True,
        db_index=True,
    )
    butir_verifikasi = models.TextField("Butir verifikasi", blank=True)
    catatan_verifikasi = models.TextField("Catatan verifikasi", max_length=1000, blank=True)
    alasan_penolakan = models.TextField("Alasan penolakan", max_length=700, blank=True)
    diverifikasi_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="klaim_diverifikasi",
    )
    diverifikasi_pada = models.DateTimeField(null=True, blank=True)

    nama_penerima = models.CharField("Nama penerima", max_length=100, blank=True)
    tanggal_serah_terima = models.DateField(null=True, blank=True)
    catatan_serah_terima = models.TextField("Catatan serah terima", max_length=700, blank=True)
    diserahkan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="klaim_diserahkan",
    )

    dibuat_pada = models.DateTimeField(auto_now_add=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "klaim"
        ordering = ["-dibuat_pada"]
        verbose_name = "klaim"
        verbose_name_plural = "klaim"
        constraints = [
            models.UniqueConstraint(
                fields=["laporan"],
                condition=Q(status__in=["diajukan", "disetujui"]),
                name="satu_klaim_aktif_per_laporan",
            ),
        ]

    def __str__(self):
        return f"{self.laporan.nama_barang} — {self.get_status_display()}"

    @property
    def menunggu_verifikasi(self):
        return self.status == self.Status.DIAJUKAN

    @property
    def siap_diserahkan(self):
        return self.status == self.Status.DISETUJUI
