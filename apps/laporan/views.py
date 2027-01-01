from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from django.utils import timezone

from apps.autentikasi.context_processors import format_waktu_wib
from apps.autentikasi.decorators import peran_wajib
from apps.autentikasi.models import Pengguna
from apps.autentikasi.services import catat
from apps.pencocokan.models import Pencocokan
from apps.temuan.models import BarangTemuan

from .forms import LaporanKehilanganForm
from .media_utils import respon_foto_inline
from .models import LaporanKehilangan, RiwayatLaporan
from .services import bangun_timeline_laporan, catat_riwayat_laporan


@peran_wajib(Pengguna.Peran.MAHASISWA)
@require_http_methods(["GET", "POST"])
def buat_laporan(request):
    form = LaporanKehilanganForm(request.POST or None, request.FILES or None)
    form.fields["tanggal_kehilangan"].widget.attrs["max"] = timezone.localdate().isoformat()
    if request.method == "POST" and form.is_valid():
        laporan = form.save(commit=False)
        laporan.pelapor = request.user
        laporan.save()
        catat_riwayat_laporan(
            laporan,
            RiwayatLaporan.Tahap.DIBUAT,
            "Laporan kehilangan diajukan",
            f"Lokasi kehilangan: {laporan.lokasi}. Menunggu peninjauan Security.",
            aktor=request.user,
        )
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


@peran_wajib(Pengguna.Peran.MAHASISWA)
def detail_laporan_mahasiswa(request, pk):
    """Halaman detail laporan lengkap dengan timeline prosedur real-time dan pratinjau foto."""
    laporan = get_object_or_404(
        LaporanKehilangan.objects.select_related("pelapor"),
        pk=pk,
        pelapor=request.user,
    )
    timeline = bangun_timeline_laporan(laporan, untuk_security=False)
    return render(
        request,
        "laporan/detail.html",
        {"laporan": laporan, "timeline": timeline},
    )


@peran_wajib(Pengguna.Peran.MAHASISWA, Pengguna.Peran.SECURITY)
def timeline_laporan_json(request, pk):
    """Endpoint JSON real-time untuk memantau timeline prosedur laporan."""
    laporan = LaporanKehilangan.objects.filter(pk=pk).select_related("pelapor").first()
    if laporan is None:
        raise Http404
    if request.user.is_mahasiswa and laporan.pelapor_id != request.user.pk:
        raise Http404
    data = bangun_timeline_laporan(laporan, untuk_security=request.user.is_security)
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store"
    return response


@peran_wajib(Pengguna.Peran.MAHASISWA, Pengguna.Peran.SECURITY)
def dasbor_status_json(request):
    """Endpoint JSON real-time untuk sinkronisasi ringkasan dan status dasbor."""
    sekarang = timezone.localtime()
    if request.user.is_security:
        from apps.klaim.models import Klaim

        payload = {
            "role": "security",
            "server_time_iso": sekarang.isoformat(),
            "server_time_label": format_waktu_wib(sekarang),
            "metrics": {
                "laporan_total": LaporanKehilangan.objects.count(),
                "laporan_baru": LaporanKehilangan.objects.filter(status=LaporanKehilangan.Status.DIAJUKAN).count(),
                "laporan_perlu_cocok": LaporanKehilangan.objects.filter(
                    status__in=[LaporanKehilangan.Status.DIAJUKAN, LaporanKehilangan.Status.MENUNGGU]
                ).count(),
                "laporan_cocok": LaporanKehilangan.objects.filter(status=LaporanKehilangan.Status.COCOK).count(),
                "klaim_perlu_verifikasi": Klaim.objects.filter(status=Klaim.Status.DIAJUKAN).count(),
                "klaim_siap_serah": Klaim.objects.filter(status=Klaim.Status.DISETUJUI).count(),
                "barang_total": BarangTemuan.objects.count(),
                "barang_tersimpan": BarangTemuan.objects.filter(status=BarangTemuan.Status.TERSIMPAN).count(),
                "barang_dikembalikan_total": (
                    BarangTemuan.objects.filter(status=BarangTemuan.Status.DISERAHKAN).count()
                    + LaporanKehilangan.objects.filter(
                        status__in=[LaporanKehilangan.Status.DIAMBIL, LaporanKehilangan.Status.SELESAI]
                    ).count()
                ),
            },
        }
    else:
        laporan_qs = LaporanKehilangan.objects.filter(pelapor=request.user).select_related("pelapor")
        laporan_list = []
        laporan_aktif = 0
        for item in laporan_qs:
            if item.status not in (LaporanKehilangan.Status.SELESAI, LaporanKehilangan.Status.DIAMBIL):
                laporan_aktif += 1
            tl = bangun_timeline_laporan(item, untuk_security=False)
            laporan_list.append({
                "id": item.pk,
                "status": item.status,
                "status_display": item.get_status_display(),
                "progress_percent": tl["progress_percent"],
                "current_step_index": tl["current_step_index"],
                "panduan": tl["panduan"],
                "steps": tl["steps"],
                "latest_event": tl["events"][0] if tl["events"] else None,
                "detail_url": reverse("detail_laporan_mahasiswa", kwargs={"pk": item.pk}),
            })
        payload = {
            "role": "mahasiswa",
            "server_time_iso": sekarang.isoformat(),
            "server_time_label": format_waktu_wib(sekarang),
            "laporan_aktif": laporan_aktif,
            "laporan": laporan_list,
        }
    response = JsonResponse(payload)
    response["Cache-Control"] = "no-store"
    return response


@peran_wajib(Pengguna.Peran.SECURITY)
def daftar_security(request):
    status_filter = request.GET.get("status", "").strip()
    semua_laporan = LaporanKehilangan.objects.select_related("pelapor").all()
    if status_filter == "aktif":
        laporan = semua_laporan.filter(
            status__in=[
                LaporanKehilangan.Status.DIAJUKAN,
                LaporanKehilangan.Status.MENUNGGU,
                LaporanKehilangan.Status.COCOK,
                LaporanKehilangan.Status.MENUNGGU_DIAMBIL,
            ]
        )
    elif status_filter in dict(LaporanKehilangan.Status.choices):
        laporan = semua_laporan.filter(status=status_filter)
    else:
        status_filter = ""
        laporan = semua_laporan

    ringkasan = {
        "semua": semua_laporan.count(),
        "diajukan": semua_laporan.filter(status=LaporanKehilangan.Status.DIAJUKAN).count(),
        "menunggu": semua_laporan.filter(status=LaporanKehilangan.Status.MENUNGGU).count(),
        "cocok": semua_laporan.filter(status=LaporanKehilangan.Status.COCOK).count(),
        "menunggu_diambil": semua_laporan.filter(status=LaporanKehilangan.Status.MENUNGGU_DIAMBIL).count(),
    }
    return render(
        request,
        "laporan/security.html",
        {
            "laporan": laporan,
            "status_terpilih": status_filter,
            "ringkasan": ringkasan,
        },
    )


@peran_wajib(Pengguna.Peran.MAHASISWA, Pengguna.Peran.SECURITY)
def lihat_foto(request, pk):
    """Tampilkan foto laporan secara inline tanpa memaksa unduhan."""
    laporan = LaporanKehilangan.objects.filter(pk=pk).select_related("pelapor").first()
    if laporan is None or not laporan.foto:
        raise Http404
    if request.user.is_mahasiswa and laporan.pelapor_id != request.user.pk:
        raise Http404
    return respon_foto_inline(laporan.foto)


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
    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.SIAP_DIAMBIL,
        "Barang siap diambil di Pos Security",
        "Petugas Security telah menandai barang siap diambil pemilik dengan membawa kartu identitas.",
        aktor=request.user,
    )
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
    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.SIAP_DIAMBIL,
        "Laporan di-ACC · Siap diambil di Pos Security",
        "Petugas Security mengonfirmasi barang siap diambil pemilik di Pos Security Kampus.",
        aktor=request.user,
    )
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

    pencocokan_aktif = (
        Pencocokan.objects.filter(laporan=laporan, status=Pencocokan.Status.AKTIF)
        .select_related("barang")
        .first()
    )
    if pencocokan_aktif and pencocokan_aktif.barang.status == BarangTemuan.Status.DIPROSES:
        pencocokan_aktif.barang.status = BarangTemuan.Status.DISERAHKAN
        pencocokan_aktif.barang.save(update_fields=["status", "diperbarui_pada"])

    catat_riwayat_laporan(
        laporan,
        RiwayatLaporan.Tahap.DIAMBIL,
        "Barang dikonfirmasi sudah diambil",
        "Pemilik telah mengonfirmasi pengambilan barang dari Pos Security.",
        aktor=request.user,
    )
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
