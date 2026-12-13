from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.autentikasi.services import catat
from apps.laporan.models import LaporanKehilangan, RiwayatLaporan
from apps.laporan.services import catat_riwayat_laporan
from apps.pencocokan.models import Pencocokan
from apps.temuan.models import BarangTemuan

from .models import Klaim


PANDUAN_VERIFIKASI = {
    BarangTemuan.Jenis.ELEKTRONIK.value: (
        "Merek, tipe, dan nomor seri/IMEI sesuai.",
        "Kelengkapan dan aksesori sesuai dengan laporan.",
        "Tanda khusus atau kondisi fisik barang sesuai.",
        "Pemohon dapat menunjukkan bukti penggunaan perangkat.",
    ),
    BarangTemuan.Jenis.DOKUMEN.value: (
        "Nama dan foto pada dokumen sesuai dengan pemohon.",
        "Nomor identitas pada dokumen sesuai.",
        "Data pendukung hanya diketahui pemilik dokumen.",
        "Pemohon dapat menjelaskan isi dan keaslian dokumen.",
    ),
    BarangTemuan.Jenis.AKSESORIS.value: (
        "Warna, bahan, dan ukuran sesuai dengan laporan.",
        "Merek atau logo pada barang sesuai.",
        "Tanda khusus atau kondisi barang sesuai.",
        "Pemohon dapat menunjukkan bukti penggunaan barang.",
    ),
    BarangTemuan.Jenis.PAKAIAN.value: (
        "Ukuran, warna, dan merek pakaian sesuai.",
        "Tanda khusus, jahitan, atau noda sesuai.",
        "Bahan dan model pakaian sesuai dengan laporan.",
        "Pemohon dapat menjelaskan detail pakaian saat hilang.",
    ),
    BarangTemuan.Jenis.LAINNYA.value: (
        "Ciri khusus yang tidak terlihat pada foto sesuai.",
        "Isi atau kelengkapan barang sesuai.",
        "Kondisi fisik barang sesuai dengan laporan.",
        "Pemohon dapat menjelaskan detail barang saat hilang.",
    ),
}


def panduan_verifikasi(jenis):
    """Butir pemeriksaan kepemilikan sesuai jenis barang (FR-16)."""
    return PANDUAN_VERIFIKASI.get(jenis, PANDUAN_VERIFIKASI[BarangTemuan.Jenis.LAINNYA.value])


@transaction.atomic
def ajukan_klaim(request, laporan, pemohon, bukti_kepemilikan):
    """Buat klaim baru untuk laporan yang sudah memiliki pencocokan aktif (FR-15)."""
    laporan = (
        LaporanKehilangan.objects.select_for_update()
        .select_related("pelapor")
        .get(pk=laporan.pk)
    )
    if laporan.pelapor_id != pemohon.pk:
        raise ValidationError("Laporan ini bukan milik Anda.")

    pencocokan = (
        laporan.pencocokan.filter(status=Pencocokan.Status.AKTIF)
        .select_related("barang")
        .first()
    )
    if pencocokan is None or laporan.status != LaporanKehilangan.Status.COCOK:
        raise ValidationError("Laporan ini belum memiliki barang temuan yang cocok.")
    if pencocokan.barang.status == BarangTemuan.Status.DISERAHKAN:
        raise ValidationError("Barang temuan ini sudah diserahkan kepada pemilik lain.")
    if laporan.klaim.filter(
        status__in=[Klaim.Status.DIAJUKAN, Klaim.Status.DISETUJUI]
    ).exists():
        raise ValidationError("Masih ada klaim aktif untuk laporan ini.")
    if laporan.klaim.filter(status=Klaim.Status.DISERAHKAN).exists():
        raise ValidationError("Barang untuk laporan ini sudah diserahkan.")

    try:
        klaim = Klaim.objects.create(
            laporan=laporan,
            barang=pencocokan.barang,
            pencocokan=pencocokan,
            pemohon=pemohon,
            bukti_kepemilikan=bukti_kepemilikan,
        )
    except IntegrityError as error:
        raise ValidationError("Klaim gagal dibuat karena data sudah diproses pengguna lain.") from error

    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.KLAIM_DIAJUKAN,
        "Klaim kepemilikan diajukan",
        f"Mahasiswa mengajukan bukti kepemilikan untuk '{pencocokan.barang.nama_barang}'.",
        aktor=pemohon,
    )
    catat(
        request,
        pemohon,
        "klaim_diajukan",
        f"{laporan.nama_barang} / {pencocokan.barang.nama_barang}",
    )
    return klaim


@transaction.atomic
def verifikasi_klaim(
    request,
    klaim,
    pengguna,
    hasil,
    butir_verifikasi=None,
    catatan_verifikasi="",
    alasan_penolakan="",
):
    """Simpan hasil verifikasi kepemilikan oleh Security (FR-16, FR-17, FR-18)."""
    klaim = (
        Klaim.objects.select_for_update()
        .select_related("laporan", "barang")
        .get(pk=klaim.pk)
    )
    if klaim.status != Klaim.Status.DIAJUKAN:
        raise ValidationError("Klaim ini sudah diverifikasi dan tidak dapat diubah.")

    if hasil not in Klaim.HasilVerifikasi.values:
        raise ValidationError("Hasil verifikasi tidak valid.")

    butir = [butir.strip() for butir in (butir_verifikasi or []) if butir.strip()]
    if hasil == Klaim.HasilVerifikasi.SESUAI and not butir:
        raise ValidationError("Centang minimal satu butir verifikasi sebelum menyetujui klaim.")
    if hasil == Klaim.HasilVerifikasi.TIDAK_SESUAI and not alasan_penolakan.strip():
        raise ValidationError("Alasan penolakan wajib diisi.")

    klaim.hasil_verifikasi = hasil
    klaim.butir_verifikasi = "\n".join(butir)
    klaim.catatan_verifikasi = catatan_verifikasi
    klaim.alasan_penolakan = alasan_penolakan if hasil == Klaim.HasilVerifikasi.TIDAK_SESUAI else ""
    klaim.diverifikasi_oleh = pengguna
    klaim.diverifikasi_pada = timezone.now()
    klaim.status = (
        Klaim.Status.DISETUJUI
        if hasil == Klaim.HasilVerifikasi.SESUAI
        else Klaim.Status.DITOLAK
    )
    klaim.save(
        update_fields=[
            "hasil_verifikasi",
            "butir_verifikasi",
            "catatan_verifikasi",
            "alasan_penolakan",
            "diverifikasi_oleh",
            "diverifikasi_pada",
            "status",
            "diperbarui_pada",
        ]
    )

    aksi = (
        "klaim_diverifikasi"
        if klaim.status == Klaim.Status.DISETUJUI
        else "klaim_ditolak"
    )
    if klaim.status == Klaim.Status.DISETUJUI:
        catat_riwayat_laporan(
            klaim.laporan,
            RiwayatLaporan.Tahap.KLAIM_DISETUJUI,
            "Klaim kepemilikan disetujui Security",
            catatan_verifikasi or "Bukti kepemilikan sesuai. Silakan datang ke Pos Security untuk serah terima.",
            aktor=pengguna,
        )
    else:
        catat_riwayat_laporan(
            klaim.laporan,
            RiwayatLaporan.Tahap.KLAIM_DITOLAK,
            "Klaim ditolak · perlu bukti tambahan",
            alasan_penolakan,
            aktor=pengguna,
        )
    catat(
        request,
        pengguna,
        aksi,
        f"{klaim.laporan.nama_barang} / {klaim.barang.nama_barang}: {klaim.get_hasil_verifikasi_display()}",
    )
    return klaim


@transaction.atomic
def catat_serah_terima(
    request,
    klaim,
    pengguna,
    nama_penerima,
    tanggal_serah_terima,
    catatan_serah_terima="",
):
    """Catat serah terima barang dan selesaikan laporan (FR-19)."""
    klaim = (
        Klaim.objects.select_for_update()
        .select_related("laporan", "barang")
        .get(pk=klaim.pk)
    )
    if klaim.status != Klaim.Status.DISETUJUI:
        raise ValidationError("Serah terima hanya dapat dicatat untuk klaim yang disetujui.")
    if tanggal_serah_terima > timezone.localdate():
        raise ValidationError("Tanggal serah terima tidak boleh di masa depan.")

    laporan = LaporanKehilangan.objects.select_for_update().get(pk=klaim.laporan_id)
    barang = BarangTemuan.objects.select_for_update().get(pk=klaim.barang_id)

    klaim.status = Klaim.Status.DISERAHKAN
    klaim.nama_penerima = nama_penerima
    klaim.tanggal_serah_terima = tanggal_serah_terima
    klaim.catatan_serah_terima = catatan_serah_terima
    klaim.diserahkan_oleh = pengguna
    klaim.save(
        update_fields=[
            "status",
            "nama_penerima",
            "tanggal_serah_terima",
            "catatan_serah_terima",
            "diserahkan_oleh",
            "diperbarui_pada",
        ]
    )

    laporan.status = LaporanKehilangan.Status.SELESAI
    laporan.save(update_fields=["status"])
    barang.status = BarangTemuan.Status.DISERAHKAN
    barang.save(update_fields=["status", "diperbarui_pada"])

    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.SERAH_TERIMA,
        "Serah terima dicatat · prosedur selesai",
        f"Barang diterima oleh {nama_penerima} pada {tanggal_serah_terima:%d/%m/%Y}."
        + (f" Catatan: {catatan_serah_terima}" if catatan_serah_terima else ""),
        aktor=pengguna,
    )
    catat(
        request,
        pengguna,
        "serah_terima_dicatat",
        f"{laporan.nama_barang} kepada {nama_penerima}",
    )
    catat(
        request,
        pengguna,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )
    return klaim
