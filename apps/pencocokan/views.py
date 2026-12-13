from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.autentikasi.decorators import peran_wajib
from apps.autentikasi.models import Pengguna
from apps.laporan.models import LaporanKehilangan
from apps.laporan.services import bangun_timeline_laporan
from apps.temuan.models import BarangTemuan

from .forms import PencarianBarangForm, PencocokanForm
from .models import Pencocokan
from .services import batalkan_pencocokan, buat_pencocokan, cari_barang_temuan, tandai_menunggu


def _filter_pencarian(form):
    if form.is_valid():
        data = form.cleaned_data
        return {
            "q": data.get("q", ""),
            "jenis": data.get("jenis", ""),
            "lokasi": data.get("lokasi", ""),
            "tanggal": data.get("tanggal"),
        }
    return {}


@peran_wajib(Pengguna.Peran.SECURITY)
def pencarian(request):
    """Pusat pencarian barang temuan dan antrean laporan untuk pencocokan (FR-11)."""
    form = PencarianBarangForm(request.GET or None)
    hasil = cari_barang_temuan(**_filter_pencarian(form))

    laporan_antre = (
        LaporanKehilangan.objects.filter(
            status__in=[LaporanKehilangan.Status.DIAJUKAN, LaporanKehilangan.Status.MENUNGGU]
        )
        .select_related("pelapor")
        .order_by("dibuat_pada")
    )
    pencocokan_aktif = (
        Pencocokan.objects.filter(status=Pencocokan.Status.AKTIF)
        .select_related("laporan__pelapor", "barang", "dicocokkan_oleh")
    )

    return render(
        request,
        "pencocokan/pencarian.html",
        {
            "form": form,
            "hasil": hasil,
            "laporan_antre": laporan_antre,
            "pencocokan_aktif": pencocokan_aktif,
        },
    )


@peran_wajib(Pengguna.Peran.SECURITY)
@require_http_methods(["GET"])
def detail_laporan(request, pk):
    """Detail laporan dan antarmuka pencocokan manual dengan barang temuan (FR-12, FR-14)."""
    laporan = get_object_or_404(
        LaporanKehilangan.objects.select_related("pelapor"), pk=pk
    )
    pencocokan_aktif = (
        laporan.pencocokan.filter(status=Pencocokan.Status.AKTIF)
        .select_related("barang", "dicocokkan_oleh")
        .first()
    )

    form_pencarian = PencarianBarangForm(request.GET or None)
    kandidat = cari_barang_temuan(**_filter_pencarian(form_pencarian), tersedia_saja=True)

    return render(
        request,
        "pencocokan/detail.html",
        {
            "laporan": laporan,
            "pencocokan_aktif": pencocokan_aktif,
            "timeline": bangun_timeline_laporan(laporan, untuk_security=True),
            "form_pencarian": form_pencarian,
            "kandidat": kandidat,
            "form_pencocokan": PencocokanForm(),
        },
    )


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def cocokkan_barang(request, pk):
    """Simpan pencocokan manual yang dipilih Security."""
    laporan = get_object_or_404(
        LaporanKehilangan.objects.select_related("pelapor"), pk=pk
    )
    form = PencocokanForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Pilih satu barang temuan yang akan dicocokkan.")
        return redirect("detail_pencocokan", pk=laporan.pk)

    barang = get_object_or_404(BarangTemuan, pk=form.cleaned_data["barang_id"])
    try:
        buat_pencocokan(
            request,
            laporan,
            barang,
            request.user,
            form.cleaned_data.get("catatan", ""),
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(
            request,
            f"Laporan {laporan.nama_barang} berhasil dicocokkan dengan {barang.nama_barang}.",
        )
    return redirect("detail_pencocokan", pk=laporan.pk)


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def batalkan(request, pk):
    """Batalkan pencocokan aktif agar laporan dapat dicocokkan ulang."""
    laporan = get_object_or_404(LaporanKehilangan, pk=pk)
    pencocokan = get_object_or_404(
        Pencocokan, laporan=laporan, status=Pencocokan.Status.AKTIF
    )
    try:
        batalkan_pencocokan(
            request, pencocokan, request.user, request.POST.get("alasan", "").strip()
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(
            request,
            "Pencocokan dibatalkan. Laporan berstatus Menunggu dan dapat dicocokkan ulang.",
        )
    return redirect("detail_pencocokan", pk=laporan.pk)


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def tandai_belum_cocok(request, pk):
    """Tandai laporan belum menemukan kecocokan (status Menunggu)."""
    laporan = get_object_or_404(LaporanKehilangan, pk=pk)
    try:
        tandai_menunggu(request, laporan, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(
            request,
            f"Laporan {laporan.nama_barang} ditandai Menunggu sampai ada barang temuan yang cocok.",
        )
    return redirect("detail_pencocokan", pk=laporan.pk)
