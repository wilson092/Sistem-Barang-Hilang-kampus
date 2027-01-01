import hashlib
import secrets
import requests

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.klaim.models import Klaim
from apps.laporan.models import LaporanKehilangan
from apps.laporan.services import bangun_timeline_laporan
from apps.temuan.models import BarangTemuan

from .decorators import peran_wajib
from .forms import GoogleNimForm, LoginForm, LupaPasswordForm, RegistrasiForm
from .models import MAKS_GAGAL_LOGIN, Pengguna
from .services import catat

PESAN_LOGIN_SALAH = "NIM atau kata sandi salah."
GOOGLE_STATE_SESSION_KEY = "google_oauth_state"
GOOGLE_PROFILE_SESSION_KEY = "google_oauth_profile"


def landing(request):
    laporan_total = LaporanKehilangan.objects.count()
    temuan_tersimpan = BarangTemuan.objects.filter(
        status__in=[BarangTemuan.Status.TERSIMPAN, BarangTemuan.Status.DIPROSES]
    ).count()
    barang_dikembalikan = (
        BarangTemuan.objects.filter(status=BarangTemuan.Status.DISERAHKAN).count()
        + LaporanKehilangan.objects.filter(
            status__in=[LaporanKehilangan.Status.DIAMBIL, LaporanKehilangan.Status.SELESAI]
        ).count()
    )
    temuan_publik = BarangTemuan.objects.filter(
        status__in=[BarangTemuan.Status.TERSIMPAN, BarangTemuan.Status.DIPROSES]
    ).order_by("-tanggal_ditemukan", "-dibuat_pada")[:4]
    return render(
        request,
        "landing.html",
        {
            "stat_laporan_total": laporan_total,
            "stat_temuan_tersimpan": temuan_tersimpan,
            "stat_barang_dikembalikan": barang_dikembalikan,
            "temuan_publik": temuan_publik,
        },
    )


def login_view(request):
    """FR-01 / UC-01."""
    if request.user.is_authenticated:
        return redirect("dasbor")

    form = LoginForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        nim = form.cleaned_data["nim"]
        password = form.cleaned_data["password"]
        user = Pengguna.objects.filter(nim=nim).first()

        # NF-04: akun terkunci ditolak, termasuk bila kata sandinya benar.
        if user and user.terkunci:
            catat(request, user, "login_ditolak_terkunci")
            form.add_error(
                None,
                f"Akun terkunci karena terlalu banyak percobaan gagal. "
                f"Coba lagi dalam {user.sisa_menit_kunci()} menit.",
            )
        elif user is None or not user.is_active or not user.check_password(password):
            if user:
                user.catat_gagal_login()
                catat(request, user, "login_gagal")
                if user.terkunci:
                    catat(request, user, "akun_terkunci", f"Gagal login {MAKS_GAGAL_LOGIN} kali berturut-turut")
            else:
                catat(request, None, "login_gagal", "NIM tidak dikenal", username=nim)
            # Pesan sama untuk NIM salah maupun kata sandi salah (FR-01).
            form.add_error(None, PESAN_LOGIN_SALAH)
        else:
            user.reset_gagal_login()
            login(request, user)  # membuat ulang kunci sesi (anti session fixation)
            catat(request, user, "login")
            return redirect("dasbor")

    return render(request, "autentikasi/login.html", {"form": form})


def google_login(request):
    """Mulai OAuth Google dengan state acak dan validasi callback di server."""
    if request.user.is_authenticated:
        return redirect("dasbor")
    if not settings.GOOGLE_OAUTH_CLIENT_ID or not settings.GOOGLE_OAUTH_CLIENT_SECRET:
        messages.error(request, "Login Google belum dikonfigurasi oleh pengelola aplikasi.")
        return redirect("login")

    state = secrets.token_urlsafe(32)
    request.session[GOOGLE_STATE_SESSION_KEY] = state
    params = {
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "hd": settings.GOOGLE_OAUTH_ALLOWED_DOMAIN,
        "prompt": "select_account",
    }
    from urllib.parse import urlencode
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params))


def google_callback(request):
    """Tukar authorization code, validasi token Google, lalu buat/masuk akun mahasiswa."""
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2 import id_token
    expected_state = request.session.pop(GOOGLE_STATE_SESSION_KEY, None)
    if not expected_state or not secrets.compare_digest(expected_state, request.GET.get("state", "")):
        messages.error(request, "Sesi login Google tidak valid. Silakan coba lagi.")
        return redirect("login")
    if request.GET.get("error") or not request.GET.get("code"):
        messages.error(request, "Login Google dibatalkan atau gagal.")
        return redirect("login")

    try:
        token_response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": request.GET["code"],
                "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
                "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        token_response.raise_for_status()
        token_data = token_response.json()
        claims = id_token.verify_oauth2_token(
            token_data["id_token"], GoogleRequest(), settings.GOOGLE_OAUTH_CLIENT_ID
        )
    except Exception:
        messages.error(request, "Google tidak dapat memverifikasi login. Silakan coba lagi.")
        return redirect("login")

    email = (claims.get("email") or "").strip().lower()
    domain_diizinkan = email.endswith(("@esaunggul.ac.id", "@student.esaunggul.ac.id"))
    if not claims.get("email_verified") or not domain_diizinkan:
        catat(request, None, "login_google_ditolak", "Email kampus tidak terverifikasi/diizinkan", username=email)
        messages.error(
            request,
            "Gunakan akun Google kampus @esaunggul.ac.id atau @student.esaunggul.ac.id yang sudah terverifikasi.",
        )
        return redirect("login")
    hosted_domain = claims.get("hd")
    if hosted_domain and hosted_domain not in {"esaunggul.ac.id", "student.esaunggul.ac.id"}:
        messages.error(request, "Google tidak mengonfirmasi bahwa akun dikelola oleh domain kampus.")
        return redirect("login")

    # Email kampus bernomor (mis. 20240801022@esaunggul.ac.id) langsung dipakai sebagai NIM.
    # Jika prefix memuat huruf (mis. wilsonfabian6218@student.esaunggul.ac.id), minta NIM di langkah berikutnya.
    nim_prefix = email.partition("@")[0]
    nim = nim_prefix if nim_prefix.isdigit() else ""
    # Google subject adalah identifier stabil; email/nama dapat berubah.
    username_google = "google_" + hashlib.sha256(claims["sub"].encode()).hexdigest()[:40]
    pengguna_google = Pengguna.objects.filter(username=username_google).first()
    if pengguna_google:
        if not pengguna_google.is_active or not pengguna_google.is_mahasiswa:
            messages.error(request, "Akun ini tidak diizinkan masuk melalui Google.")
            return redirect("login")
        pengguna_google.kontak = email
        pengguna_google.nama = (claims.get("name") or pengguna_google.nama)[:100]
        pengguna_google.save(update_fields=["kontak", "nama"])
        login(request, pengguna_google)
        catat(request, pengguna_google, "login_google")
        return redirect("dasbor")

    if nim:
        user = Pengguna.objects.filter(nim=nim).first()
        if user:
            # Hindari mengaitkan identitas Google ke akun Security atau akun dengan email lain.
            if not user.is_mahasiswa or (user.kontak and user.kontak.lower() != email):
                messages.error(request, "NIM sudah terkait dengan akun lain. Hubungi pengelola aplikasi.")
                return redirect("login")
            user.username = username_google
            user.kontak = email
            user.nama = (claims.get("name") or user.nama)[:100]
            user.set_unusable_password()
            user.save(update_fields=["username", "kontak", "nama", "password"])
            login(request, user)
            catat(request, user, "akun_google_ditautkan")
            return redirect("dasbor")
    else:
        request.session[GOOGLE_PROFILE_SESSION_KEY] = {
            "sub": claims["sub"],
            "email": email,
            "name": (claims.get("name") or "Mahasiswa")[:100],
        }
        return redirect("nim_google")

    # Buat akun baru untuk akun kampus yang belum memiliki akun lokal.
    user = Pengguna.objects.create_user(
        username=username_google,
        password=secrets.token_urlsafe(32),
        nama=(claims.get("name") or "Mahasiswa")[:100],
        nim=nim,
        kontak=email,
        role=Pengguna.Peran.MAHASISWA,
    )
    user.set_unusable_password()
    user.save(update_fields=["password"])
    login(request, user)
    catat(request, user, "registrasi_google")
    return redirect("dasbor")


def google_nim(request):
    """Lengkapi NIM setelah Google memverifikasi email kampus."""
    profile = request.session.get(GOOGLE_PROFILE_SESSION_KEY)
    if not profile:
        return redirect("login")

    form = GoogleNimForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username_google = "google_" + hashlib.sha256(profile["sub"].encode()).hexdigest()[:40]
        user = Pengguna.objects.create_user(
            username=username_google,
            password=secrets.token_urlsafe(32),
            nama=profile["name"],
            nim=form.cleaned_data["nim"],
            kontak=profile["email"],
            role=Pengguna.Peran.MAHASISWA,
        )
        user.set_unusable_password()
        user.save(update_fields=["password"])
        request.session.pop(GOOGLE_PROFILE_SESSION_KEY, None)
        login(request, user)
        catat(request, user, "registrasi_google")
        return redirect("dasbor")
    return render(request, "autentikasi/google_nim.html", {"form": form})


def registrasi(request):
    """Buat akun Mahasiswa baru dan mulai sesi pengguna tersebut."""
    if request.user.is_authenticated:
        return redirect("dasbor")

    form = RegistrasiForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        catat(request, user, "registrasi")
        login(request, user)
        messages.success(
            request,
            f"Akun tersimpan di database. Username Anda: {user.username}. "
            "Kata sandi menggunakan sandi yang Anda daftarkan.",
        )
        return redirect("dasbor")
    return render(request, "autentikasi/registrasi.html", {"form": form})


@require_POST
def logout_view(request):
    """FR-02: logout mengakhiri sesi."""
    if request.user.is_authenticated:
        catat(request, request.user, "logout")
    logout(request)
    messages.success(request, "Anda telah keluar.")
    return redirect("login")


@login_required
def dasbor(request):
    """Arahkan pengguna ke dasbor sesuai perannya."""
    if request.user.is_security:
        return redirect("dasbor_security")
    return redirect("dasbor_mahasiswa")


@peran_wajib(Pengguna.Peran.MAHASISWA)
def dasbor_mahasiswa(request):
    laporan = list(LaporanKehilangan.objects.filter(pelapor=request.user).select_related("pelapor"))
    laporan_items = [
        {"laporan": item, "timeline": bangun_timeline_laporan(item, untuk_security=False)}
        for item in laporan
    ]
    laporan_aktif = sum(
        1
        for item in laporan
        if item.status not in (LaporanKehilangan.Status.SELESAI, LaporanKehilangan.Status.DIAMBIL)
    )
    return render(
        request,
        "mahasiswa/dasbor.html",
        {
            "laporan": laporan,
            "laporan_items": laporan_items,
            "laporan_aktif": laporan_aktif,
        },
    )


@peran_wajib(Pengguna.Peran.SECURITY)
def dasbor_security(request):
    laporan = (
        LaporanKehilangan.objects.select_related("pelapor")
        .filter(
            status__in=[
                LaporanKehilangan.Status.DIAJUKAN,
                LaporanKehilangan.Status.MENUNGGU,
                LaporanKehilangan.Status.COCOK,
                LaporanKehilangan.Status.MENUNGGU_DIAMBIL,
            ]
        )
        .order_by("dibuat_pada")[:5]
    )
    klaim_antre = (
        Klaim.objects.select_related("laporan", "barang", "pemohon")
        .filter(status__in=[Klaim.Status.DIAJUKAN, Klaim.Status.DISETUJUI])
        .order_by("status", "dibuat_pada")[:5]
    )
    barang_temuan = BarangTemuan.objects.all()[:5]
    hari_ini = timezone.localdate()
    awal_bulan = hari_ini.replace(day=1)
    konteks = {
        "laporan": laporan,
        "klaim_antre": klaim_antre,
        "barang_temuan": barang_temuan,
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
        "barang_diserahkan_bulan_ini": BarangTemuan.objects.filter(
            status=BarangTemuan.Status.DISERAHKAN,
            diperbarui_pada__date__gte=awal_bulan,
            diperbarui_pada__date__lte=hari_ini,
        ).count(),
    }
    return render(request, "security/dasbor.html", konteks)


def lupa_password(request):
    """NF-06: minta tautan reset kata sandi (berlaku 30 menit, sekali pakai)."""
    form = LupaPasswordForm(request.POST or None)
    tautan_dev = None

    if request.method == "POST" and form.is_valid():
        user = Pengguna.objects.filter(nim=form.cleaned_data["nim"], is_active=True).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            tautan = request.build_absolute_uri(
                reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token})
            )
            # PENGEMBANGAN: email dicetak di terminal server (EMAIL_BACKEND=console).
            # Ganti ke SMTP/SMS ke `user.kontak` saat deployment.
            send_mail(
                "Reset kata sandi",
                f"Buka tautan berikut untuk membuat kata sandi baru (berlaku 30 menit, sekali pakai):\n{tautan}\n",
                settings.DEFAULT_FROM_EMAIL,
                [user.kontak] if user.kontak else [],
                fail_silently=True,
            )
            catat(request, user, "reset_password_diminta")
            if settings.DEBUG:
                tautan_dev = tautan

        # Respons sama baik akun ada maupun tidak, agar NIM tidak bisa ditebak.
        return render(
            request,
            "autentikasi/lupa_password.html",
            {"form": LupaPasswordForm(), "terkirim": True, "tautan_dev": tautan_dev},
        )

    return render(request, "autentikasi/lupa_password.html", {"form": form})


class ResetPasswordConfirmView(PasswordResetConfirmView):
    """Form kata sandi baru dari tautan reset. Membuka kunci akun setelah berhasil."""

    template_name = "autentikasi/reset_password.html"
    success_url = reverse_lazy("login")
    post_reset_login = False

    def form_valid(self, form):
        response = super().form_valid(form)
        self.user.reset_gagal_login()
        catat(self.request, self.user, "reset_password_berhasil")
        messages.success(self.request, "Kata sandi berhasil diubah. Silakan login.")
        return response
