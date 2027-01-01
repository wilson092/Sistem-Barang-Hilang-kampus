from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.autentikasi.decorators import peran_wajib
from apps.autentikasi.models import Pengguna
from apps.autentikasi.services import catat
from apps.klaim.models import Klaim
from apps.laporan.media_utils import respon_foto_inline
from apps.laporan.models import LaporanKehilangan
from apps.pencocokan.models import Pencocokan

from .forms import BarangTemuanForm
from .models import BarangTemuan


@peran_wajib(Pengguna.Peran.SECURITY)
@require_http_methods(["GET", "POST"])
def catat_barang(request):
    form = BarangTemuanForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        barang = form.save(commit=False)
        barang.dicatat_oleh = request.user
        barang.save()
        catat(request, request.user, "barang_temuan_dicatat", barang.nama_barang)
        messages.success(request, f"Barang temuan {barang.nama_barang} berhasil dicatat.")
        return redirect("daftar_barang_security")
    return render(request, "temuan/form.html", {"form": form, "mode": "baru"})


@peran_wajib(Pengguna.Peran.SECURITY)
@require_http_methods(["GET", "POST"])
def ubah_barang(request, pk):
    barang = get_object_or_404(BarangTemuan, pk=pk)
    status_sebelum = barang.status
    form = BarangTemuanForm(request.POST or None, request.FILES or None, instance=barang)
    if request.method == "POST" and form.is_valid():
        barang = form.save()
        catat(request, request.user, "barang_temuan_diperbarui", barang.nama_barang)
        if barang.status != status_sebelum:
            catat(
                request,
                request.user,
                "status_barang_temuan_diperbarui",
                f"{barang.nama_barang}: {barang.get_status_display()}",
            )
        messages.success(request, f"Data {barang.nama_barang} berhasil diperbarui.")
        return redirect("daftar_barang_security")
    return render(request, "temuan/form.html", {"form": form, "mode": "ubah", "barang": barang})


@peran_wajib(Pengguna.Peran.MAHASISWA, Pengguna.Peran.SECURITY)
def lihat_foto_temuan(request, pk):
    """Tampilkan foto barang temuan secara inline tanpa memaksa unduhan."""
    barang = BarangTemuan.objects.filter(pk=pk).first()
    if barang is None or not barang.foto:
        raise Http404
    if request.user.is_mahasiswa:
        memiliki_akses = (
            Pencocokan.objects.filter(
                barang=barang,
                status=Pencocokan.Status.AKTIF,
                laporan__pelapor=request.user,
            ).exists()
            or Klaim.objects.filter(barang=barang, pemohon=request.user).exists()
        )
        if not memiliki_akses:
            raise Http404
    return respon_foto_inline(barang.foto)


@peran_wajib(Pengguna.Peran.SECURITY)
def daftar_security(request):
    status_filter = request.GET.get("status", "").strip()
    semua_barang = BarangTemuan.objects.select_related("dicatat_oleh").all()
    if status_filter in dict(BarangTemuan.Status.choices):
        barang = semua_barang.filter(status=status_filter)
    else:
        status_filter = ""
        barang = semua_barang

    ringkasan = {
        "semua": semua_barang.count(),
        "tersimpan": semua_barang.filter(status=BarangTemuan.Status.TERSIMPAN).count(),
        "diproses": semua_barang.filter(status=BarangTemuan.Status.DIPROSES).count(),
        "diserahkan": semua_barang.filter(status=BarangTemuan.Status.DISERAHKAN).count(),
    }
    return render(
        request,
        "temuan/security.html",
        {
            "barang_list": barang,
            "status_terpilih": status_filter,
            "ringkasan": ringkasan,
        },
    )


@peran_wajib(Pengguna.Peran.SECURITY)
def daftar_dikembalikan(request):
    """Daftar barang temuan yang sudah diserahkan dan laporan yang sudah diambil."""
    barang_list = BarangTemuan.objects.filter(
        status=BarangTemuan.Status.DISERAHKAN
    ).select_related("dicatat_oleh")
    laporan_list = LaporanKehilangan.objects.filter(
        status__in=[LaporanKehilangan.Status.DIAMBIL, LaporanKehilangan.Status.SELESAI]
    ).select_related("pelapor")
    return render(
        request,
        "temuan/dikembalikan.html",
        {
            "barang_list": barang_list,
            "laporan_list": laporan_list,
            "total_dikembalikan": barang_list.count() + laporan_list.count(),
        },
    )
