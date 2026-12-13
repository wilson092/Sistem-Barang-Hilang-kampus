from django.utils import timezone

HARI_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
BULAN_ID = (
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)


def format_waktu_wib(dt):
    """Format datetime lokal menjadi label ringkas berbahasa Indonesia (WIB)."""
    lokal = timezone.localtime(dt)
    hari = HARI_ID[lokal.weekday()]
    bulan = BULAN_ID[lokal.month - 1]
    return f"{hari}, {lokal.day} {bulan} {lokal.year} · {lokal:%H:%M:%S} WIB"


def waktu_kampus(request):
    """Sediakan waktu server WIB untuk jam real-time di seluruh halaman."""
    sekarang = timezone.localtime()
    return {
        "waktu_server_iso": sekarang.isoformat(),
        "waktu_server_label": format_waktu_wib(sekarang),
    }
