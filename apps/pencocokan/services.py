from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.autentikasi.services import catat
from apps.laporan.models import LaporanKehilangan, RiwayatLaporan
from apps.laporan.services import catat_riwayat_laporan
from apps.temuan.models import BarangTemuan

from .models import Pencocokan


def cari_barang_temuan(*, q="", jenis="", lokasi="", tanggal=None, tersedia_saja=False):
    """Pencarian barang temuan berdasarkan kata kunci, jenis, lokasi, dan tanggal (FR-11)."""
    hasil = BarangTemuan.objects.select_related("dicatat_oleh").all()

    if q:
        hasil = hasil.filter(
            Q(nama_barang__icontains=q)
            | Q(deskripsi__icontains=q)
            | Q(ciri_ciri__icontains=q)
        )
    if jenis:
        hasil = hasil.filter(jenis=jenis)
    if lokasi:
        hasil = hasil.filter(lokasi_ditemukan__icontains=lokasi)
    if tanggal:
        hasil = hasil.filter(tanggal_ditemukan=tanggal)
    if tersedia_saja:
        hasil = hasil.exclude(status=BarangTemuan.Status.DISERAHKAN).exclude(
            pencocokan__status=Pencocokan.Status.AKTIF
        )
    return hasil.order_by("-tanggal_ditemukan", "-dibuat_pada")


@transaction.atomic
def buat_pencocokan(request, laporan, barang, pengguna, catatan=""):
    """Cocokkan laporan dengan barang temuan dan perbarui status kedua entitas (FR-12)."""
    laporan = LaporanKehilangan.objects.select_for_update().get(pk=laporan.pk)
    barang = BarangTemuan.objects.select_for_update().get(pk=barang.pk)

    if laporan.status in (
        LaporanKehilangan.Status.MENUNGGU_DIAMBIL,
        LaporanKehilangan.Status.DIAMBIL,
        LaporanKehilangan.Status.SELESAI,
    ):
        raise ValidationError("Laporan ini sudah ditindaklanjuti atau selesai dan tidak dapat dicocokkan lagi.")
    if laporan.pencocokan.filter(status=Pencocokan.Status.AKTIF).exists():
        raise ValidationError("Laporan ini sudah memiliki pencocokan aktif.")
    if barang.status == BarangTemuan.Status.DISERAHKAN:
        raise ValidationError("Barang ini sudah diserahkan dan tidak dapat dicocokkan.")
    if barang.pencocokan.filter(status=Pencocokan.Status.AKTIF).exists():
        raise ValidationError("Barang ini sudah dicocokkan dengan laporan lain.")

    try:
        pencocokan = Pencocokan.objects.create(
            laporan=laporan,
            barang=barang,
            dicocokkan_oleh=pengguna,
            catatan=catatan,
        )
    except IntegrityError as error:
        raise ValidationError("Pencocokan gagal karena data sudah diproses pengguna lain.") from error

    laporan.status = LaporanKehilangan.Status.COCOK
    laporan.save(update_fields=["status"])
    barang.status = BarangTemuan.Status.DIPROSES
    barang.save(update_fields=["status", "diperbarui_pada"])

    ket_timeline = f"Dicocokkan dengan barang temuan '{barang.nama_barang}' (ditemukan di {barang.lokasi_ditemukan})."
    if catatan:
        ket_timeline += f" Catatan: {catatan}"
    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.DICOCOKKAN,
        "Barang temuan yang cocok ditemukan",
        ket_timeline,
        aktor=pengguna,
    )
    catat(
        request,
        pengguna,
        "pencocokan_dibuat",
        f"{laporan.nama_barang} ↔ {barang.nama_barang}",
    )
    catat(
        request,
        pengguna,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )
    return pencocokan


@transaction.atomic
def batalkan_pencocokan(request, pencocokan, pengguna, alasan=""):
    """Batalkan pencocokan aktif agar Security dapat melakukan pencocokan ulang (FR-14)."""
    pencocokan = (
        Pencocokan.objects.select_for_update()
        .select_related("laporan", "barang")
        .get(pk=pencocokan.pk)
    )
    if pencocokan.status != Pencocokan.Status.AKTIF:
        raise ValidationError("Pencocokan ini sudah dibatalkan.")

    from apps.klaim.models import Klaim

    if Klaim.objects.filter(
        pencocokan=pencocokan,
        status__in=[
            Klaim.Status.DIAJUKAN,
            Klaim.Status.DISETUJUI,
            Klaim.Status.DISERAHKAN,
        ],
    ).exists():
        raise ValidationError(
            "Pencocokan tidak dapat dibatalkan karena sudah memiliki klaim. "
            "Selesaikan atau tolak klaim terlebih dahulu."
        )

    pencocokan.status = Pencocokan.Status.DIBATALKAN
    pencocokan.dibatalkan_pada = timezone.now()
    if alasan:
        pencocokan.catatan = f"{pencocokan.catatan}\nDibatalkan: {alasan}".strip()
    pencocokan.save(update_fields=["status", "dibatalkan_pada", "catatan"])

    laporan = pencocokan.laporan
    if laporan.status != LaporanKehilangan.Status.SELESAI:
        laporan.status = LaporanKehilangan.Status.MENUNGGU
        laporan.save(update_fields=["status"])

    barang = pencocokan.barang
    if barang.status == BarangTemuan.Status.DIPROSES:
        barang.status = BarangTemuan.Status.TERSIMPAN
        barang.save(update_fields=["status", "diperbarui_pada"])

    keterangan = f"{laporan.nama_barang} ↔ {barang.nama_barang}"
    if alasan:
        keterangan = f"{keterangan}: {alasan}"
    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.PENCOCOKAN_DIBATALKAN,
        "Pencocokan dibatalkan untuk pencarian ulang",
        f"Barang '{barang.nama_barang}' dilepaskan." + (f" Alasan: {alasan}" if alasan else ""),
        aktor=pengguna,
    )
    catat(request, pengguna, "pencocokan_dibatalkan", keterangan)
    catat(
        request,
        pengguna,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )


@transaction.atomic
def tandai_menunggu(request, laporan, pengguna):
    """Tandai laporan belum menemukan kecocokan agar berstatus Menunggu (FR-13)."""
    laporan = LaporanKehilangan.objects.select_for_update().get(pk=laporan.pk)
    if laporan.status in (
        LaporanKehilangan.Status.MENUNGGU_DIAMBIL,
        LaporanKehilangan.Status.DIAMBIL,
        LaporanKehilangan.Status.SELESAI,
    ):
        raise ValidationError("Laporan ini sudah ditindaklanjuti atau selesai.")
    if laporan.pencocokan.filter(status=Pencocokan.Status.AKTIF).exists():
        raise ValidationError("Batalkan pencocokan aktif sebelum mengubah status laporan.")

    laporan.status = LaporanKehilangan.Status.MENUNGGU
    laporan.save(update_fields=["status"])
    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.MENUNGGU,
        "Laporan ditinjau · menunggu barang temuan",
        "Belum ditemukan barang temuan yang cocok. Security tetap memantau barang masuk.",
        aktor=pengguna,
    )
    catat(
        request,
        pengguna,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )
