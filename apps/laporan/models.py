from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models


class LaporanKehilangan(models.Model):
    class Jenis(models.TextChoices):
        ELEKTRONIK = "elektronik", "Elektronik"
        DOKUMEN = "dokumen", "Dokumen / Identitas"
        AKSESORIS = "aksesoris", "Aksesori"
        PAKAIAN = "pakaian", "Pakaian"
        LAINNYA = "lainnya", "Lainnya"

    class Status(models.TextChoices):
        DIAJUKAN = "diajukan", "Diajukan"
        MENUNGGU = "menunggu", "Menunggu"
        COCOK = "cocok", "Cocok"
        MENUNGGU_DIAMBIL = "menunggu_diambil", "Menunggu diambil"
        DIAMBIL = "diambil", "Diambil"
        SELESAI = "selesai", "Selesai"

    pelapor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="laporan_kehilangan",
    )
    nama_barang = models.CharField("Nama barang", max_length=120)
    jenis = models.CharField("Jenis barang", max_length=20, choices=Jenis.choices)
    deskripsi = models.TextField("Deskripsi", max_length=1000)
    lokasi = models.CharField("Lokasi kehilangan", max_length=180)
    tanggal_kehilangan = models.DateField("Tanggal kehilangan")
    ciri_ciri = models.TextField("Ciri-ciri barang", max_length=700)
    foto = models.FileField(
        "Foto (opsional)",
        upload_to="laporan/",
        blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DIAJUKAN,
        db_index=True,
    )
    dibuat_pada = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "laporan_kehilangan"
        ordering = ["-dibuat_pada"]
        verbose_name = "laporan kehilangan"
        verbose_name_plural = "laporan kehilangan"

    def __str__(self):
        return f"{self.nama_barang} — {self.pelapor.nama}"


class RiwayatLaporan(models.Model):
    """Catatan timeline prosedur real-time untuk setiap perubahan tahap laporan kehilangan."""

    class Tahap(models.TextChoices):
        DIBUAT = "dibuat", "Laporan diajukan"
        MENUNGGU = "ditinjau_menunggu", "Ditinjau & menunggu temuan"
        DICOCOKKAN = "dicocokkan", "Dicocokkan dengan barang temuan"
        PENCOCOKAN_DIBATALKAN = "pencocokan_dibatalkan", "Pencocokan dibatalkan"
        KLAIM_DIAJUKAN = "klaim_diajukan", "Klaim kepemilikan diajukan"
        KLAIM_DISETUJUI = "klaim_disetujui", "Klaim disetujui Security"
        KLAIM_DITOLAK = "klaim_ditolak", "Klaim ditolak"
        SIAP_DIAMBIL = "siap_diambil", "Siap diambil di Pos Security"
        DIAMBIL = "diambil", "Dikonfirmasi sudah diambil"
        SERAH_TERIMA = "serah_terima", "Serah terima dicatat & selesai"

    laporan = models.ForeignKey(
        LaporanKehilangan,
        on_delete=models.CASCADE,
        related_name="riwayat_prosedur",
    )
    tahap = models.CharField(max_length=32, choices=Tahap.choices, db_index=True)
    judul = models.CharField(max_length=140)
    keterangan = models.TextField(max_length=600, blank=True)
    aktor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="riwayat_laporan_dibuat",
    )
    dibuat_pada = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "riwayat_laporan"
        ordering = ["-dibuat_pada", "-id"]
        verbose_name = "riwayat prosedur laporan"
        verbose_name_plural = "riwayat prosedur laporan"

    def __str__(self):
        return f"#{self.laporan_id} · {self.judul}"
