from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from django.utils import timezone

from apps.autentikasi.decorators import peran_wajib
from apps.autentikasi.models import Pengguna
from apps.autentikasi.services import catat

from .forms import LaporanKehilanganForm
from .models import LaporanKehilangan


@peran_wajib(Pengguna.Peran.MAHASISWA)
@require_http_methods(["GET", "POST"])
def buat_laporan(request):
    form = LaporanKehilanganForm(request.POST or None, request.FILES or None)
    form.fields["tanggal_kehilangan"].widget.attrs["max"] = timezone.localdate().isoformat()
    if request.method == "POST" and form.is_valid():
        laporan = form.save(commit=False)
        laporan.pelapor = request.user
        laporan.save()
        catat(request, request.user, "laporan_kehilangan_dibuat", laporan.nama_barang)
        return redirect("laporan_berhasil", pk=laporan.pk)
    return render(request, "laporan/buat.html", {
        "form": form,
        "tanggal_hari_ini": timezone.localdate().isoformat(),
    })


@peran_wajib(Pengguna.Peran.MAHASISWA)
def laporan_berhasil(request, pk):
    laporan = get_object_or_404(LaporanKehilangan, pk=pk, pelapor=request.user)
    return render(request, "laporan/berhasil.html", {"laporan": laporan})


@peran_wajib(Pengguna.Peran.SECURITY)
def daftar_security(request):
    laporan = LaporanKehilangan.objects.select_related("pelapor").all()
    return render(request, "laporan/security.html", {"laporan": laporan})


@peran_wajib(Pengguna.Peran.MAHASISWA, Pengguna.Peran.SECURITY)
def lihat_foto(request, pk):
    laporan = LaporanKehilangan.objects.filter(pk=pk).select_related("pelapor").first()
    if laporan is None or not laporan.foto:
        raise Http404
    if request.user.is_mahasiswa and laporan.pelapor_id != request.user.pk:
        raise Http404
    return FileResponse(
        laporan.foto.open("rb"),
        as_attachment=True,
        filename=laporan.foto.name.rsplit("/", 1)[-1],
        content_type="application/octet-stream",
    )


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def tandai_menunggu_diambil(request, pk):
    """Tandai laporan yang sudah dicocokkan sebagai siap diambil di Pos Security."""
    laporan = get_object_or_404(LaporanKehilangan, pk=pk)
    if laporan.status != LaporanKehilangan.Status.COCOK:
        messages.error(request, "Laporan harus berstatus Cocok sebelum ditandai siap diambil.")
        return redirect("detail_pencocokan", pk=laporan.pk)

    laporan.status = LaporanKehilangan.Status.MENUNGGU_DIAMBIL
    laporan.save(update_fields=["status"])
    catat(
        request,
        request.user,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )
    messages.success(
        request,
        f"{laporan.nama_barang} siap diambil di Pos Security. Mahasiswa dapat mengonfirmasi pengambilan dari dasbornya.",
    )
    return redirect("detail_pencocokan", pk=laporan.pk)


@peran_wajib(Pengguna.Peran.SECURITY)
@require_POST
def acc_laporan(request, pk):
    """ACC langsung laporan kehilangan agar berstatus Menunggu diambil."""
    laporan = get_object_or_404(LaporanKehilangan, pk=pk)
    if laporan.status not in (
        LaporanKehilangan.Status.DIAJUKAN,
        LaporanKehilangan.Status.MENUNGGU,
    ):
        messages.error(request, "Laporan ini tidak dapat di-ACC dari status saat ini.")
        return redirect("daftar_laporan_security")

    laporan.status = LaporanKehilangan.Status.MENUNGGU_DIAMBIL
    laporan.save(update_fields=["status"])
    catat(
        request,
        request.user,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )
    messages.success(
        request,
        f"Laporan {laporan.nama_barang} di-ACC. Status sekarang Menunggu diambil di Pos Security.",
    )
    return redirect("daftar_laporan_security")


@peran_wajib(Pengguna.Peran.MAHASISWA)
@require_POST
def konfirmasi_diambil(request, pk):
    """Mahasiswa mengonfirmasi barang sudah diambil dari Pos Security."""
    laporan = get_object_or_404(LaporanKehilangan, pk=pk, pelapor=request.user)
    if laporan.status != LaporanKehilangan.Status.MENUNGGU_DIAMBIL:
        messages.error(request, "Laporan ini belum berstatus Menunggu diambil.")
        return redirect("dasbor_mahasiswa")

    laporan.status = LaporanKehilangan.Status.DIAMBIL
    laporan.save(update_fields=["status"])
    catat(
        request,
        request.user,
        "status_laporan_diperbarui",
        f"{laporan.nama_barang}: {laporan.get_status_display()}",
    )
    messages.success(
        request,
        f"Terima kasih. Status laporan {laporan.nama_barang} diperbarui menjadi Diambil.",
    )
    return redirect("dasbor_mahasiswa")
