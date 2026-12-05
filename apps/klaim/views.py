from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.autentikasi.decorators import peran_wajib
from apps.autentikasi.models import Pengguna
from apps.laporan.models import LaporanKehilangan
from apps.pencocokan.models import Pencocokan
from apps.temuan.models import BarangTemuan

from .forms import (
    FilterKlaimForm,
    PengajuanKlaimForm,
    SerahTerimaForm,
    VerifikasiKlaimForm,
)
from .models import Klaim
from .services import ajukan_klaim, catat_serah_terima, verifikasi_klaim


def _pesan_error_form(form, bawaan):
    for field in form:
        for error in field.errors:
            return error
    for error in form.non_field_errors():
        return error
    return bawaan


@peran_wajib(Pengguna.Peran.MAHASISWA)
def daftar_mahasiswa(request):
    """Daftar klaim milik mahasiswa yang sedang login."""
    klaim = (
        Klaim.objects.filter(pemohon=request.user)
        .select_related("laporan", "barang", "diverifikasi_oleh", "diserahkan_oleh")
        .order_by("-dibuat_pada")
    )
    laporan_cocok = (
        LaporanKehilangan.objects.filter(
            pelapor=request.user, status=LaporanKehilangan.Status.COCOK
        )
        .select_related("pelapor")
        .order_by("-dibuat_pada")
    )
    return render(
        request,
        "klaim/mahasiswa_daftar.html",
        {"klaim_list": klaim, "laporan_cocok": laporan_cocok},
    )


@peran_wajib(Pengguna.Peran.MAHASISWA)
def detail_mahasiswa(request, pk):
    """Detail klaim untuk satu laporan milik mahasiswa (FR-15, FR-18)."""
    laporan = get_object_or_404(
        LaporanKehilangan.objects.select_related("pelapor"), pk=pk, pelapor=request.user
    )
    pencocokan = (
        laporan.pencocokan.filter(status=Pencocokan.Status.AKTIF)
        .select_related("barang")
        .first()
    )
    klaim_list = list(
        laporan.klaim.select_related(
            "diverifikasi_oleh", "diserahkan_oleh", "barang"
        ).order_by("-dibuat_pada")
    )
    klaim_aktif = next(
        (
            klaim
            for klaim in klaim_list
            if klaim.status in (Klaim.Status.DIAJUKAN, Klaim.Status.DISETUJUI)
        ),
        None,
    )
    klaim_terbaru = klaim_list[0] if klaim_list else None
    klaim_tampil = klaim_aktif or klaim_terbaru
    sudah_diserahkan = any(
        klaim.status == Klaim.Status.DISERAHKAN for klaim in klaim_list
    )
    bisa_ajukan = bool(
        pencocokan
        and laporan.status == LaporanKehilangan.Status.COCOK
        and pencocokan.barang.status != BarangTemuan.Status.DISERAHKAN
        and klaim_aktif is None
        and not sudah_diserahkan
    )

    return render(
        request,
        "klaim/mahasiswa_detail.html",
        {
            "laporan": laporan,
            "pencocokan": pencocokan,
            "klaim_list": klaim_list,
            "klaim_aktif": klaim_aktif,
            "klaim_terbaru": klaim_terbaru,
            "klaim_tampil": klaim_tampil,
            "bisa_ajukan": bisa_ajukan,
            "form": PengajuanKlaimForm(),
        },
    )


@peran_wajib(Pengguna.Peran.MAHASISWA)
@require_POST
def ajukan(request, pk):
    """Simpan pengajuan klaim baru dari mahasiswa."""
    laporan = get_object_or_404(LaporanKehilangan, pk=pk, pelapor=request.user)
    form = PengajuanKlaimForm(request.POST)
    if not form.is_valid():
        messages.error(
            request,
            _pesan_error_form(
                form, "Periksa kembali bukti kepemilikan sebelum mengirim klaim."
            ),
        )
        return redirect("detail_klaim_mahasiswa", pk=laporan.pk)

    try:
        ajukan_klaim(
            request,
            laporan,
            request.user,
            form.cleaned_data["bukti_kepemilikan"],
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(
            request,
            "Klaim berhasil diajukan. Security akan memverifikasi bukti kepemilikan Anda.",
        )
    return redirect("detail_klaim_mahasiswa", pk=laporan.pk)


@peran_wajib(Pengguna.Peran.SECURITY)
def daftar_security(request):
    """Daftar seluruh klaim untuk diverifikasi dan diserahterimakan."""
    form = FilterKlaimForm(request.GET or None)
    status = form.cleaned_data.get("status", "") if form.is_valid() else ""

    klaim = (
        Klaim.objects.select_related(
            "laporan__pelapor", "barang", "pemohon", "diverifikasi_oleh"
        )
        .order_by("status", "-dibuat_pada")
    )
    if status:
        klaim = klaim.filter(status=status)

    ringkasan = {
        value: Klaim.objects.filter(status=value).count()
        for value in Klaim.Status.values
    }

    return render(
        request,
        "klaim/security_daftar.html",
        {
            "form": form,
            "klaim_list": klaim,
            "status_terpilih": status,
            "ringkasan": ringkasan,
            "total_klaim": sum(ringkasan.values()),
        },
    )


@peran_wajib(Pengguna.Peran.SECURITY)
def detail_security(request, pk):
    """Detail klaim beserta form verifikasi atau serah terima (FR-16 s.d. FR-19)."""
    klaim = get_object_or_404(
        Klaim.objects.select_related(
            "laporan__pelapor",
            "barang",
            "pemohon",
            "pencocokan",
            "diverifikasi_oleh",
            "diserahkan_oleh",
        ),
        pk=pk,
    )
    riwayat = klaim.laporan.klaim.select_related(
        "diverifikasi_oleh", "diserahkan_oleh"
    ).order_by("-dibuat_pada")

    return render(
        request,
        "klaim/security_detail.html",
        {
            "klaim": klaim,
            "riwayat": riwayat,
            "form_verifikasi": VerifikasiKlaimForm(jenis=klaim.barang.jenis),
            "form_serah_terima": SerahTerimaForm(),
        },
    )


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def verifikasi(request, pk):
    """Catat hasil verifikasi kepemilikan oleh Security."""
    klaim = get_object_or_404(Klaim.objects.select_related("barang"), pk=pk)
    form = VerifikasiKlaimForm(request.POST, jenis=klaim.barang.jenis)
    if not form.is_valid():
        messages.error(
            request,
            _pesan_error_form(form, "Periksa kembali hasil verifikasi klaim."),
        )
        return redirect("detail_klaim_security", pk=klaim.pk)

    try:
        klaim = verifikasi_klaim(
            request,
            klaim,
            request.user,
            form.cleaned_data["hasil"],
            form.cleaned_data["butir_verifikasi"],
            form.cleaned_data["catatan_verifikasi"],
            form.cleaned_data["alasan_penolakan"],
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if klaim.status == Klaim.Status.DISETUJUI:
            messages.success(
                request,
                "Klaim disetujui. Catat serah terima setelah pemilik mengambil barang.",
            )
        else:
            messages.success(
                request,
                "Klaim ditolak dengan alasan yang tercatat. Mahasiswa dapat mengajukan klaim ulang.",
            )
    return redirect("detail_klaim_security", pk=klaim.pk)


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def serah_terima(request, pk):
    """Catat serah terima barang dan selesaikan laporan."""
    klaim = get_object_or_404(Klaim, pk=pk)
    form = SerahTerimaForm(request.POST)
    if not form.is_valid():
        messages.error(
            request,
            _pesan_error_form(form, "Periksa data serah terima sebelum menyimpan."),
        )
        return redirect("detail_klaim_security", pk=klaim.pk)

    try:
        catat_serah_terima(
            request,
            klaim,
            request.user,
            form.cleaned_data["nama_penerima"],
            form.cleaned_data["tanggal_serah_terima"],
            form.cleaned_data["catatan_serah_terima"],
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(
            request,
            "Serah terima berhasil dicatat. Laporan ditandai Selesai dan barang berstatus Diserahkan.",
        )
    return redirect("detail_klaim_security", pk=klaim.pk)
