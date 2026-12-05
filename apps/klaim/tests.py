from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.autentikasi.models import LogAktivitas, Pengguna
from apps.laporan.models import LaporanKehilangan
from apps.pencocokan.models import Pencocokan
from apps.pencocokan.services import batalkan_pencocokan, buat_pencocokan
from apps.temuan.models import BarangTemuan

from .models import Klaim
from .services import ajukan_klaim, catat_serah_terima, verifikasi_klaim


class DasarKlaimTest(TestCase):
    def setUp(self):
        self.security = Pengguna.objects.create_user(
            username="security-klaim",
            password="Password123",
            nama="Security Klaim",
            nim="9002001",
            role=Pengguna.Peran.SECURITY,
        )
        self.mahasiswa = Pengguna.objects.create_user(
            username="mahasiswa-klaim",
            password="Password123",
            nama="Mahasiswa Klaim",
            nim="8002001",
            kontak="081234567891",
            role=Pengguna.Peran.MAHASISWA,
        )
        self.mahasiswa_lain = Pengguna.objects.create_user(
            username="mahasiswa-lain",
            password="Password123",
            nama="Mahasiswa Lain",
            nim="8002002",
            kontak="081234567892",
            role=Pengguna.Peran.MAHASISWA,
        )
        self.laporan = LaporanKehilangan.objects.create(
            pelapor=self.mahasiswa,
            nama_barang="Dompet kulit cokelat",
            jenis=LaporanKehilangan.Jenis.AKSESORIS,
            deskripsi="Dompet tertinggal di kantin.",
            lokasi="Kantin Gedung C",
            tanggal_kehilangan=timezone.localdate(),
            ciri_ciri="Ada resleting rusak dan kartu nama di dalamnya.",
        )
        self.barang = BarangTemuan.objects.create(
            nama_barang="Dompet cokelat",
            jenis=BarangTemuan.Jenis.AKSESORIS,
            deskripsi="Dompet ditemukan di meja kantin.",
            nama_penemu="Petugas Kantin",
            lokasi_ditemukan="Kantin Gedung C",
            tanggal_ditemukan=timezone.localdate(),
            lokasi_penyimpanan="Pos Security Kampus",
            ciri_ciri="Kulit cokelat, resleting rusak.",
            dicatat_oleh=self.security,
        )
        self.pencocokan = buat_pencocokan(
            None, self.laporan, self.barang, self.security, "Cocok."
        )

    def buat_klaim(self, bukti="Ada kartu nama atas nama saya dan resleting rusak."):
        return ajukan_klaim(None, self.laporan, self.mahasiswa, bukti)


class AksesKlaimTest(DasarKlaimTest):
    def test_mahasiswa_dapat_membuka_klaim_sendiri(self):
        self.client.force_login(self.mahasiswa)

        response = self.client.get(
            reverse("detail_klaim_mahasiswa", kwargs={"pk": self.laporan.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ajukan klaim")
        self.assertContains(response, 'name="bukti_kepemilikan"')

    def test_mahasiswa_tidak_dapat_membuka_klaim_milik_orang_lain(self):
        self.client.force_login(self.mahasiswa_lain)

        response = self.client.get(
            reverse("detail_klaim_mahasiswa", kwargs={"pk": self.laporan.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_mahasiswa_tidak_boleh_membuka_daftar_klaim_security(self):
        self.client.force_login(self.mahasiswa)

        response = self.client.get(reverse("daftar_klaim_security"))

        self.assertEqual(response.status_code, 403)

    def test_security_tidak_boleh_membuka_daftar_klaim_mahasiswa(self):
        self.client.force_login(self.security)

        response = self.client.get(reverse("daftar_klaim_mahasiswa"))

        self.assertEqual(response.status_code, 403)

    def test_tamu_diarahkan_ke_login(self):
        response = self.client.get(reverse("daftar_klaim_mahasiswa"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('daftar_klaim_mahasiswa')}",
            fetch_redirect_response=False,
        )


class PengajuanKlaimTest(DasarKlaimTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.mahasiswa)

    def test_klaim_dapat_diajukan_untuk_laporan_yang_sudah_cocok(self):
        response = self.client.post(
            reverse("ajukan_klaim", kwargs={"pk": self.laporan.pk}),
            {"bukti_kepemilikan": "Ada kartu nama saya dan resleting bagian dalam rusak."},
        )

        self.assertRedirects(
            response,
            reverse("detail_klaim_mahasiswa", kwargs={"pk": self.laporan.pk}),
            fetch_redirect_response=False,
        )
        klaim = Klaim.objects.get()
        self.assertEqual(klaim.status, Klaim.Status.DIAJUKAN)
        self.assertEqual(klaim.pemohon, self.mahasiswa)
        self.assertEqual(klaim.barang, self.barang)
        self.assertEqual(klaim.pencocokan, self.pencocokan)
        self.assertIn("kartu nama", klaim.bukti_kepemilikan)
        self.assertTrue(
            LogAktivitas.objects.filter(
                pengguna=self.mahasiswa, aksi="klaim_diajukan"
            ).exists()
        )

    def test_klaim_tidak_dapat_diajukan_tanpa_pencocokan(self):
        laporan_baru = LaporanKehilangan.objects.create(
            pelapor=self.mahasiswa,
            nama_barang="Payung biru",
            jenis=LaporanKehilangan.Jenis.AKSESORIS,
            deskripsi="Payung hilang.",
            lokasi="Gedung A",
            tanggal_kehilangan=timezone.localdate(),
            ciri_ciri="Biru.",
        )

        response = self.client.post(
            reverse("ajukan_klaim", kwargs={"pk": laporan_baru.pk}),
            {"bukti_kepemilikan": "Payung saya memiliki gagang hitam dan stiker kecil."},
            follow=True,
        )

        self.assertContains(response, "belum memiliki barang temuan yang cocok")
        self.assertFalse(Klaim.objects.exists())

    def test_klaim_aktif_tidak_dapat_diajukan_dua_kali(self):
        self.buat_klaim()

        response = self.client.post(
            reverse("ajukan_klaim", kwargs={"pk": self.laporan.pk}),
            {"bukti_kepemilikan": "Saya mengirim bukti kedua yang berbeda dan lengkap."},
            follow=True,
        )

        self.assertContains(response, "Masih ada klaim aktif")
        self.assertEqual(Klaim.objects.count(), 1)

    def test_bukti_dengan_data_sensitif_ditolak(self):
        response = self.client.post(
            reverse("ajukan_klaim", kwargs={"pk": self.laporan.pk}),
            {"bukti_kepemilikan": "Password akun saya adalah rahasia123 dan pola HP saya."},
            follow=True,
        )

        self.assertContains(response, "Jangan mencantumkan password")
        self.assertFalse(Klaim.objects.exists())

    def test_mahasiswa_lain_tidak_dapat_mengajukan_klaim(self):
        self.client.force_login(self.mahasiswa_lain)

        response = self.client.post(
            reverse("ajukan_klaim", kwargs={"pk": self.laporan.pk}),
            {"bukti_kepemilikan": "Barang ini sebenarnya milik saya dan bukan milik orang lain."},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Klaim.objects.exists())


class VerifikasiKlaimTest(DasarKlaimTest):
    def setUp(self):
        super().setUp()
        self.klaim = self.buat_klaim()
        self.client.force_login(self.security)

    def test_security_melihat_panduan_sesuai_jenis_barang(self):
        response = self.client.get(
            reverse("detail_klaim_security", kwargs={"pk": self.klaim.pk})
        )

        self.assertContains(response, "Warna, bahan, dan ukuran sesuai")
        self.assertContains(response, "Ada kartu nama atas nama saya")
        self.assertContains(response, "BUKTI KEPEMILIKAN DARI MAHASISWA")

    def test_persetujuan_memerlukan_minimal_satu_butir_verifikasi(self):
        response = self.client.post(
            reverse("verifikasi_klaim", kwargs={"pk": self.klaim.pk}),
            {"hasil": Klaim.HasilVerifikasi.SESUAI, "catatan_verifikasi": "Sesuai."},
            follow=True,
        )

        self.assertContains(response, "Centang minimal satu butir")
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DIAJUKAN)

    def test_klaim_dapat_disetujui_dengan_hasil_sesuai(self):
        response = self.client.post(
            reverse("verifikasi_klaim", kwargs={"pk": self.klaim.pk}),
            {
                "hasil": Klaim.HasilVerifikasi.SESUAI,
                "butir_verifikasi": [
                    "Warna, bahan, dan ukuran sesuai dengan laporan.",
                    "Tanda khusus atau kondisi barang sesuai.",
                ],
                "catatan_verifikasi": "Kartu nama dan resleting rusak sesuai.",
            },
        )

        self.assertRedirects(
            response,
            reverse("detail_klaim_security", kwargs={"pk": self.klaim.pk}),
            fetch_redirect_response=False,
        )
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DISETUJUI)
        self.assertEqual(self.klaim.hasil_verifikasi, Klaim.HasilVerifikasi.SESUAI)
        self.assertEqual(self.klaim.diverifikasi_oleh, self.security)
        self.assertIn("Warna, bahan", self.klaim.butir_verifikasi)
        self.assertTrue(
            LogAktivitas.objects.filter(
                pengguna=self.security, aksi="klaim_diverifikasi"
            ).exists()
        )

    def test_penolakan_wajib_menyertakan_alasan(self):
        response = self.client.post(
            reverse("verifikasi_klaim", kwargs={"pk": self.klaim.pk}),
            {"hasil": Klaim.HasilVerifikasi.TIDAK_SESUAI},
            follow=True,
        )

        self.assertContains(response, "Alasan penolakan wajib diisi")
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DIAJUKAN)

    def test_klaim_dapat_ditolak_dengan_alasan(self):
        response = self.client.post(
            reverse("verifikasi_klaim", kwargs={"pk": self.klaim.pk}),
            {
                "hasil": Klaim.HasilVerifikasi.TIDAK_SESUAI,
                "alasan_penolakan": "Ciri barang tidak sesuai dengan bukti yang dikirim.",
            },
        )

        self.assertRedirects(
            response,
            reverse("detail_klaim_security", kwargs={"pk": self.klaim.pk}),
            fetch_redirect_response=False,
        )
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DITOLAK)
        self.assertEqual(self.klaim.hasil_verifikasi, Klaim.HasilVerifikasi.TIDAK_SESUAI)
        self.assertIn("Ciri barang tidak sesuai", self.klaim.alasan_penolakan)
        self.assertTrue(
            LogAktivitas.objects.filter(
                pengguna=self.security, aksi="klaim_ditolak"
            ).exists()
        )

    def test_klaim_yang_sudah_diverifikasi_tidak_dapat_diubah(self):
        verifikasi_klaim(
            None,
            self.klaim,
            self.security,
            Klaim.HasilVerifikasi.SESUAI,
            ["Warna sesuai."],
            "Sesuai.",
        )

        response = self.client.post(
            reverse("verifikasi_klaim", kwargs={"pk": self.klaim.pk}),
            {
                "hasil": Klaim.HasilVerifikasi.TIDAK_SESUAI,
                "alasan_penolakan": "Mencoba mengubah hasil.",
            },
            follow=True,
        )

        self.assertContains(response, "sudah diverifikasi")
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DISETUJUI)

    def test_mahasiswa_melihat_alasan_penolakan_dan_dapat_mengajukan_ulang(self):
        verifikasi_klaim(
            None,
            self.klaim,
            self.security,
            Klaim.HasilVerifikasi.TIDAK_SESUAI,
            [],
            "",
            "Bukti belum cukup.",
        )
        self.client.force_login(self.mahasiswa)

        response = self.client.get(
            reverse("detail_klaim_mahasiswa", kwargs={"pk": self.laporan.pk})
        )

        self.assertContains(response, "Bukti belum cukup.")
        self.assertContains(response, "Ajukan klaim ulang")

        self.client.post(
            reverse("ajukan_klaim", kwargs={"pk": self.laporan.pk}),
            {"bukti_kepemilikan": "Saya menambahkan foto kartu nama dan nomor seri dompet."},
        )

        self.assertEqual(Klaim.objects.count(), 2)
        self.assertEqual(
            Klaim.objects.filter(status=Klaim.Status.DIAJUKAN).count(), 1
        )
        self.assertEqual(
            Klaim.objects.filter(status=Klaim.Status.DITOLAK).count(), 1
        )


class SerahTerimaKlaimTest(DasarKlaimTest):
    def setUp(self):
        super().setUp()
        self.klaim = self.buat_klaim()
        self.client.force_login(self.security)

    def setujui(self):
        verifikasi_klaim(
            None,
            self.klaim,
            self.security,
            Klaim.HasilVerifikasi.SESUAI,
            ["Warna, bahan, dan ukuran sesuai dengan laporan."],
            "Sesuai.",
        )
        self.klaim.refresh_from_db()

    def test_serah_terima_hanya_untuk_klaim_yang_disetujui(self):
        response = self.client.post(
            reverse("serah_terima_klaim", kwargs={"pk": self.klaim.pk}),
            {
                "nama_penerima": "Mahasiswa Klaim",
                "tanggal_serah_terima": timezone.localdate().isoformat(),
            },
            follow=True,
        )

        self.assertContains(response, "hanya dapat dicatat untuk klaim yang disetujui")
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DIAJUKAN)

    def test_serah_terima_menyelesaikan_laporan_dan_menyerahkan_barang(self):
        self.setujui()

        response = self.client.post(
            reverse("serah_terima_klaim", kwargs={"pk": self.klaim.pk}),
            {
                "nama_penerima": "Mahasiswa Klaim",
                "tanggal_serah_terima": timezone.localdate().isoformat(),
                "catatan_serah_terima": "Diterima langsung di pos Security.",
            },
        )

        self.assertRedirects(
            response,
            reverse("detail_klaim_security", kwargs={"pk": self.klaim.pk}),
            fetch_redirect_response=False,
        )
        self.klaim.refresh_from_db()
        self.laporan.refresh_from_db()
        self.barang.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DISERAHKAN)
        self.assertEqual(self.klaim.nama_penerima, "Mahasiswa Klaim")
        self.assertEqual(self.klaim.diserahkan_oleh, self.security)
        self.assertEqual(self.laporan.status, LaporanKehilangan.Status.SELESAI)
        self.assertEqual(self.barang.status, BarangTemuan.Status.DISERAHKAN)
        self.assertTrue(
            LogAktivitas.objects.filter(aksi="serah_terima_dicatat").exists()
        )

    def test_tanggal_serah_terima_masa_depan_ditolak(self):
        self.setujui()
        besok = timezone.localdate() + timedelta(days=1)

        response = self.client.post(
            reverse("serah_terima_klaim", kwargs={"pk": self.klaim.pk}),
            {
                "nama_penerima": "Mahasiswa Klaim",
                "tanggal_serah_terima": besok.isoformat(),
            },
            follow=True,
        )

        self.assertContains(response, "tidak boleh di masa depan")
        self.klaim.refresh_from_db()
        self.assertEqual(self.klaim.status, Klaim.Status.DISETUJUI)

    def test_pencocokan_tidak_dapat_dibatalkan_saat_masih_ada_klaim(self):
        with self.assertRaises(ValidationError):
            batalkan_pencocokan(None, self.pencocokan, self.security)

        self.pencocokan.refresh_from_db()
        self.assertEqual(self.pencocokan.status, Pencocokan.Status.AKTIF)

    def test_pencocokan_dapat_dibatalkan_setelah_klaim_ditolak(self):
        verifikasi_klaim(
            None,
            self.klaim,
            self.security,
            Klaim.HasilVerifikasi.TIDAK_SESUAI,
            [],
            "",
            "Bukti belum cukup.",
        )

        batalkan_pencocokan(None, self.pencocokan, self.security)

        self.pencocokan.refresh_from_db()
        self.laporan.refresh_from_db()
        self.barang.refresh_from_db()
        self.assertEqual(self.pencocokan.status, Pencocokan.Status.DIBATALKAN)
        self.assertEqual(self.laporan.status, LaporanKehilangan.Status.MENUNGGU)
        self.assertEqual(self.barang.status, BarangTemuan.Status.TERSIMPAN)
