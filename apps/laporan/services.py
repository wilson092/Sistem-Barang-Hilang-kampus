from django.urls import reverse
from django.utils import timezone

from apps.autentikasi.context_processors import format_waktu_wib
from apps.klaim.models import Klaim
from apps.pencocokan.models import Pencocokan

from .models import LaporanKehilangan, RiwayatLaporan


def catat_riwayat_laporan(laporan, tahap, judul, keterangan="", aktor=None):
    """Simpan entri timeline prosedur real-time untuk satu laporan kehilangan."""
    return RiwayatLaporan.objects.create(
        laporan=laporan,
        tahap=tahap,
        judul=judul[:140],
        keterangan=(keterangan or "")[:600],
        aktor=aktor,
    )


def format_waktu_relatif(dt):
    """Format selisih waktu ke bahasa Indonesia yang ringkas."""
    selisih = max(0, int((timezone.now() - dt).total_seconds()))
    if selisih < 60:
        return "Baru saja"
    menit = selisih // 60
    if menit < 60:
        return f"{menit} menit lalu"
    jam = menit // 60
    if jam < 24:
        return f"{jam} jam lalu"
    hari = jam // 24
    return f"{hari} hari lalu"


def _event_dict(event_id, tahap, judul, keterangan, waktu, aktor=None):
    lokal = timezone.localtime(waktu)
    return {
        "id": event_id,
        "tahap": tahap,
        "judul": judul,
        "keterangan": keterangan,
        "aktor_nama": aktor.nama if aktor else "Sistem",
        "aktor_peran": aktor.get_role_display() if aktor else "Otomatis",
        "waktu_iso": lokal.isoformat(),
        "waktu_label": format_waktu_wib(lokal),
        "relatif_label": format_waktu_relatif(lokal),
    }


def _riwayat_sintetis(laporan, pencocokan_terakhir, klaim_list):
    """Fallback timeline untuk data laporan lama sebelum RiwayatLaporan ada."""
    events = [
        _event_dict(
            f"syn-buat-{laporan.pk}",
            RiwayatLaporan.Tahap.DIBUAT,
            "Laporan kehilangan diajukan",
            f"{laporan.nama_barang} dilaporkan hilang di {laporan.lokasi}.",
            laporan.dibuat_pada,
            laporan.pelapor,
        )
    ]
    if pencocokan_terakhir:
        events.append(
            _event_dict(
                f"syn-cocok-{pencocokan_terakhir.pk}",
                RiwayatLaporan.Tahap.DICOCOKKAN,
                "Barang temuan dicocokkan",
                f"Dicocokkan dengan {pencocokan_terakhir.barang.nama_barang}.",
                pencocokan_terakhir.dibuat_pada,
                pencocokan_terakhir.dicocokkan_oleh,
            )
        )
        if pencocokan_terakhir.dibatalkan_pada:
            events.append(
                _event_dict(
                    f"syn-batal-{pencocokan_terakhir.pk}",
                    RiwayatLaporan.Tahap.PENCOCOKAN_DIBATALKAN,
                    "Pencocokan dibatalkan",
                    "Security mencari barang temuan lain yang lebih sesuai.",
                    pencocokan_terakhir.dibatalkan_pada,
                    pencocokan_terakhir.dicocokkan_oleh,
                )
            )
    for klaim in reversed(klaim_list):
        events.append(
            _event_dict(
                f"syn-klaim-{klaim.pk}",
                RiwayatLaporan.Tahap.KLAIM_DIAJUKAN,
                "Klaim kepemilikan diajukan",
                "Bukti kepemilikan dikirim untuk diverifikasi Security.",
                klaim.dibuat_pada,
                klaim.pemohon,
            )
        )
        if klaim.diverifikasi_pada:
            disetujui = klaim.status in (Klaim.Status.DISETUJUI, Klaim.Status.DISERAHKAN)
            events.append(
                _event_dict(
                    f"syn-verif-{klaim.pk}",
                    RiwayatLaporan.Tahap.KLAIM_DISETUJUI if disetujui else RiwayatLaporan.Tahap.KLAIM_DITOLAK,
                    "Klaim disetujui Security" if disetujui else "Klaim ditolak Security",
                    klaim.catatan_verifikasi if disetujui else klaim.alasan_penolakan,
                    klaim.diverifikasi_pada,
                    klaim.diverifikasi_oleh,
                )
            )
        if klaim.status == Klaim.Status.DISERAHKAN:
            events.append(
                _event_dict(
                    f"syn-serah-{klaim.pk}",
                    RiwayatLaporan.Tahap.SERAH_TERIMA,
                    "Serah terima barang dicatat",
                    f"Diterima oleh {klaim.nama_penerima}.",
                    klaim.diperbarui_pada,
                    klaim.diserahkan_oleh,
                )
            )
    events.sort(key=lambda item: item["waktu_iso"], reverse=True)
    return events


def _panduan_untuk_status(laporan, pencocokan_aktif, klaim_terbaru):
    status = laporan.status
    if status == LaporanKehilangan.Status.DIAJUKAN:
        return {
            "judul": "Menunggu peninjauan Security",
            "pesan": "Laporan sudah masuk antrean pos keamanan. Anda dapat memantau status secara real-time dari halaman ini.",
            "aksi_label": "",
            "aksi_url": "",
        }
    if status == LaporanKehilangan.Status.MENUNGGU:
        return {
            "judul": "Menunggu barang temuan yang cocok",
            "pesan": "Security telah meninjau laporan dan terus memantau barang temuan yang masuk di pos keamanan.",
            "aksi_label": "",
            "aksi_url": "",
        }
    if status == LaporanKehilangan.Status.COCOK:
        if klaim_terbaru and klaim_terbaru.status == Klaim.Status.DIAJUKAN:
            return {
                "judul": "Klaim sedang diverifikasi Security",
                "pesan": "Petugas Security sedang memeriksa bukti kepemilikan Anda. Siapkan identitas mahasiswa (KTM/KTP) untuk pengambilan.",
                "aksi_label": "Pantau status klaim",
                "aksi_url": reverse("detail_klaim_mahasiswa", kwargs={"pk": laporan.pk}),
            }
        if klaim_terbaru and klaim_terbaru.status == Klaim.Status.DISETUJUI:
            return {
                "judul": "Klaim disetujui — datang ke Pos Security",
                "pesan": "Bawa KTM/identitas mahasiswa ke Pos Security Kampus untuk proses serah terima barang.",
                "aksi_label": "Lihat detail klaim",
                "aksi_url": reverse("detail_klaim_mahasiswa", kwargs={"pk": laporan.pk}),
            }
        if klaim_terbaru and klaim_terbaru.status == Klaim.Status.DITOLAK:
            return {
                "judul": "Klaim sebelumnya ditolak — ajukan ulang",
                "pesan": f"Alasan penolakan: {klaim_terbaru.alasan_penolakan or 'Bukti belum mencukupi'}. Anda dapat mengajukan klaim ulang dengan bukti yang lebih jelas.",
                "aksi_label": "Ajukan klaim ulang",
                "aksi_url": reverse("detail_klaim_mahasiswa", kwargs={"pk": laporan.pk}),
            }
        return {
            "judul": "Barang cocok ditemukan!",
            "pesan": "Security telah mencocokkan laporan Anda dengan barang temuan. Ajukan klaim kepemilikan atau tunggu konfirmasi siap diambil.",
            "aksi_label": "Ajukan klaim kepemilikan",
            "aksi_url": reverse("detail_klaim_mahasiswa", kwargs={"pk": laporan.pk}),
        }
    if status == LaporanKehilangan.Status.MENUNGGU_DIAMBIL:
        return {
            "judul": "Barang siap diambil di Pos Security",
            "pesan": "Silakan datang ke Pos Security Kampus dengan membawa KTM/KTP, lalu konfirmasi setelah barang Anda terima.",
            "aksi_label": "",
            "aksi_url": "",
        }
    return {
        "judul": "Prosedur selesai",
        "pesan": "Barang telah kembali ke pemilik dan seluruh riwayat prosedur tercatat di sistem.",
        "aksi_label": "",
        "aksi_url": "",
    }


def bangun_timeline_laporan(laporan, *, untuk_security=False):
    """Bangun struktur timeline prosedur real-time yang informatif untuk satu laporan."""
    pencocokan_aktif = (
        laporan.pencocokan.filter(status=Pencocokan.Status.AKTIF)
        .select_related("barang", "dicocokkan_oleh")
        .first()
    )
    pencocokan_terakhir = (
        pencocokan_aktif
        or laporan.pencocokan.select_related("barang", "dicocokkan_oleh").first()
    )
    klaim_list = list(
        laporan.klaim.select_related(
            "barang", "pemohon", "diverifikasi_oleh", "diserahkan_oleh"
        ).order_by("-dibuat_pada")
    )
    klaim_terbaru = klaim_list[0] if klaim_list else None

    riwayat_rows = list(
        laporan.riwayat_prosedur.select_related("aktor").order_by("-dibuat_pada", "-id")
    )
    if riwayat_rows:
        events = [
            _event_dict(
                row.pk,
                row.tahap,
                row.judul,
                row.keterangan,
                row.dibuat_pada,
                row.aktor,
            )
            for row in riwayat_rows
        ]
    else:
        events = _riwayat_sintetis(laporan, pencocokan_terakhir, klaim_list)

    events_by_tahap = {}
    for ev in reversed(events):
        events_by_tahap[ev["tahap"]] = ev

    status = laporan.status
    sudah_selesai = status in (
        LaporanKehilangan.Status.DIAMBIL,
        LaporanKehilangan.Status.SELESAI,
    )
    sudah_cocok_atau_lanjut = status in (
        LaporanKehilangan.Status.COCOK,
        LaporanKehilangan.Status.MENUNGGU_DIAMBIL,
        LaporanKehilangan.Status.DIAMBIL,
        LaporanKehilangan.Status.SELESAI,
    )

    step1 = {
        "nomor": 1,
        "key": "pelaporan",
        "judul": "Laporan Diajukan",
        "state": "done",
        "waktu_label": format_waktu_wib(laporan.dibuat_pada),
        "detail": f"Dilaporkan oleh {laporan.pelapor.nama} ({laporan.lokasi}).",
    }

    if sudah_cocok_atau_lanjut:
        ev2 = events_by_tahap.get(RiwayatLaporan.Tahap.DICOCOKKAN)
        step2_state = "done"
        if pencocokan_aktif:
            step2_detail = f"Cocok dengan {pencocokan_aktif.barang.nama_barang}."
        elif status == LaporanKehilangan.Status.MENUNGGU_DIAMBIL:
            step2_detail = "Disetujui langsung oleh Security untuk pengambilan."
        else:
            step2_detail = "Proses pemeriksaan barang selesai."
        step2_waktu = ev2["waktu_label"] if ev2 else format_waktu_wib(
            pencocokan_aktif.dibuat_pada if pencocokan_aktif else laporan.dibuat_pada
        )
    else:
        ev_tunggu = events_by_tahap.get(RiwayatLaporan.Tahap.MENUNGGU)
        step2_state = "active"
        step2_detail = (
            "Security terus memantau barang temuan yang masuk."
            if status == LaporanKehilangan.Status.MENUNGGU
            else "Menunggu peninjauan & pencocokan petugas Security."
        )
        step2_waktu = ev_tunggu["waktu_label"] if ev_tunggu else "Sedang diproses"

    step2 = {
        "nomor": 2,
        "key": "pencocokan",
        "judul": "Peninjauan & Pencocokan",
        "state": step2_state,
        "waktu_label": step2_waktu,
        "detail": step2_detail,
    }

    if sudah_selesai or status == LaporanKehilangan.Status.MENUNGGU_DIAMBIL or (
        klaim_terbaru and klaim_terbaru.status in (Klaim.Status.DISETUJUI, Klaim.Status.DISERAHKAN)
    ):
        ev_siap = (
            events_by_tahap.get(RiwayatLaporan.Tahap.SIAP_DIAMBIL)
            or events_by_tahap.get(RiwayatLaporan.Tahap.KLAIM_DISETUJUI)
        )
        step3_state = "done" if sudah_selesai else "active"
        if status == LaporanKehilangan.Status.MENUNGGU_DIAMBIL:
            step3_detail = "Barang siap diambil pemilik di Pos Security Kampus."
        elif klaim_terbaru and klaim_terbaru.status == Klaim.Status.DISETUJUI:
            step3_detail = "Klaim disetujui; menunggu pengambilan & serah terima."
        else:
            step3_detail = "Verifikasi kepemilikan & persiapan pengambilan selesai."
        step3_waktu = (
            ev_siap["waktu_label"]
            if ev_siap
            else (
                format_waktu_wib(klaim_terbaru.diverifikasi_pada)
                if klaim_terbaru and klaim_terbaru.diverifikasi_pada
                else "Terverifikasi"
            )
        )
    elif klaim_terbaru and klaim_terbaru.status == Klaim.Status.DITOLAK:
        step3_state = "warning"
        step3_detail = f"Klaim ditolak: {klaim_terbaru.alasan_penolakan or 'Silakan ajukan klaim ulang.'}"
        step3_waktu = (
            format_waktu_wib(klaim_terbaru.diverifikasi_pada)
            if klaim_terbaru.diverifikasi_pada
            else "Perlu klaim ulang"
        )
    elif klaim_terbaru and klaim_terbaru.status == Klaim.Status.DIAJUKAN:
        step3_state = "active"
        step3_detail = "Bukti kepemilikan sedang diperiksa oleh petugas Security."
        step3_waktu = format_waktu_wib(klaim_terbaru.dibuat_pada)
    elif status == LaporanKehilangan.Status.COCOK:
        step3_state = "active"
        step3_detail = "Menunggu pengajuan klaim mahasiswa atau konfirmasi siap diambil."
        step3_waktu = "Tahap saat ini"
    else:
        step3_state = "pending"
        step3_detail = "Berjalan setelah laporan dicocokkan atau di-ACC Security."
        step3_waktu = "Menunggu tahap sebelumnya"

    step3 = {
        "nomor": 3,
        "key": "verifikasi",
        "judul": "Verifikasi & Siap Diambil",
        "state": step3_state,
        "waktu_label": step3_waktu,
        "detail": step3_detail,
    }

    if sudah_selesai:
        ev_akhir = (
            events_by_tahap.get(RiwayatLaporan.Tahap.SERAH_TERIMA)
            or events_by_tahap.get(RiwayatLaporan.Tahap.DIAMBIL)
        )
        step4_state = "done"
        if klaim_terbaru and klaim_terbaru.status == Klaim.Status.DISERAHKAN:
            step4_detail = f"Diterima oleh {klaim_terbaru.nama_penerima}."
        elif status == LaporanKehilangan.Status.DIAMBIL:
            step4_detail = "Pengambilan barang telah dikonfirmasi oleh pemilik."
        else:
            step4_detail = "Barang telah diserahkan dan kasus ditutup."
        step4_waktu = ev_akhir["waktu_label"] if ev_akhir else "Selesai"
    else:
        step4_state = "pending"
        step4_detail = "Penyerahan barang di Pos Security dengan verifikasi identitas."
        step4_waktu = "Belum selesai"

    step4 = {
        "nomor": 4,
        "key": "selesai",
        "judul": "Serah Terima & Selesai",
        "state": step4_state,
        "waktu_label": step4_waktu,
        "detail": step4_detail,
    }

    steps = [step1, step2, step3, step4]
    done_count = sum(1 for s in steps if s["state"] == "done")
    if sudah_selesai:
        progress = 100
        current_index = 4
    else:
        active_indices = [s["nomor"] for s in steps if s["state"] in ("active", "warning")]
        current_index = active_indices[-1] if active_indices else max(1, done_count)
        progress = min(90, max(25, int((done_count + 0.5) / 4 * 100)))

    matched_item = None
    if pencocokan_aktif:
        barang = pencocokan_aktif.barang
        matched_item = {
            "id": barang.pk,
            "nama_barang": barang.nama_barang,
            "jenis_display": barang.get_jenis_display(),
            "lokasi_ditemukan": barang.lokasi_ditemukan,
            "tanggal_ditemukan_label": barang.tanggal_ditemukan.strftime("%d %b %Y"),
            "status_display": barang.get_status_display(),
            "foto_url": reverse("foto_temuan", kwargs={"pk": barang.pk}) if barang.foto else "",
            "lokasi_penyimpanan": barang.lokasi_penyimpanan if untuk_security else "Pos Security Kampus",
        }

    claim_summary = None
    if klaim_terbaru:
        claim_summary = {
            "id": klaim_terbaru.pk,
            "status": klaim_terbaru.status,
            "status_display": klaim_terbaru.get_status_display(),
            "alasan_penolakan": klaim_terbaru.alasan_penolakan,
            "detail_url": (
                reverse("detail_klaim_security", kwargs={"pk": klaim_terbaru.pk})
                if untuk_security
                else reverse("detail_klaim_mahasiswa", kwargs={"pk": laporan.pk})
            ),
        }

    sekarang = timezone.localtime()
    return {
        "laporan_id": laporan.pk,
        "nama_barang": laporan.nama_barang,
        "status": laporan.status,
        "status_display": laporan.get_status_display(),
        "progress_percent": progress,
        "current_step_index": current_index,
        "steps": steps,
        "events": events,
        "event_count": len(events),
        "panduan": _panduan_untuk_status(laporan, pencocokan_aktif, klaim_terbaru),
        "matched_item": matched_item,
        "claim_summary": claim_summary,
        "server_time_iso": sekarang.isoformat(),
        "server_time_label": format_waktu_wib(sekarang),
    }
