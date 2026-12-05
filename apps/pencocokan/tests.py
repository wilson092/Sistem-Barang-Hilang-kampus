from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.autentikasi.models import LogAktivitas, Pengguna
from apps.laporan.models import LaporanKehilangan
from apps.temuan.models import BarangTemuan

from .models import Pencocokan
from .services import buat_pencocokan


class DasarPencocokanTest(TestCase):
    def setUp(self):
        self.security = Pengguna.objects.create_user(
            username="security-cocok",
            password="Password123",
            nama="Security Cocok",
            nim="9001001",
            role=Pengguna.Peran.SECURITY,
        )
        self.mahasiswa = Pengguna.objects.create_user(
            username="mahasiswa-cocok",
            password="Password123",
            nama="Mahasiswa Pencari",
            nim="8001001",
            kontak="081234567890",
            role=Pengguna.Peran.MAHASISWA,
        )
        self.laporan = LaporanKehilangan.objects.create(
            pelapor=self.mahasiswa,
            nama_barang="Payung lipat biru",
            jenis=LaporanKehilangan.Jenis.AKSESORIS,
            deskripsi="Payung tertinggal di gedung A setelah kelas.",
            lokasi="Gedung A",
            tanggal_kehilangan=timezone.localdate(),
            ciri_ciri="Warna biru dengan motif garis putih.",
        )
        self.barang = BarangTemuan.objects.create(
            nama_barang="Payung biru motif garis",
            jenis=BarangTemuan.Jenis.AKSESORIS,
            deskripsi="Ditemukan di lobi gedung A.",
            nama_penemu="Petugas Kebersihan",
            kontak_penemu="081200000000",
            lokasi_ditemukan="Gedung A",
            tanggal_ditemukan=timezone.localdate(),
            lokasi_penyimpanan="Pos Security Kampus",
            ciri_ciri="Motif garis putih, gagang hitam.",
            dicatat_oleh=self.security,
        )
        self.barang_lain = BarangTemuan.objects.create(
            nama_barang="Botol minum hitam",
            jenis=BarangTemuan.Jenis.LAINNYA,
            deskripsi="Botol tertinggal di kantin.",
            nama_penemu="Mahasiswa lain",
            lokasi_ditemukan="Kantin",
            tanggal_ditemukan=timezone.localdate(),
            lokasi_penyimpanan="Pos Security Kampus",
            dicatat_oleh=self.security,
        )


class AksesPencocokanTest(DasarPencocokanTest):
    def test_security_dapat_membuka_halaman_pencarian(self):
        self.client.force_login(self.security)

        response = self.client.get(reverse("pencarian_pencocokan"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pencarian barang temuan")
        self.assertContains(response, "Payung biru motif garis")

    def test_mahasiswa_tidak_boleh_membuka_halaman_pencocokan(self):
        self.client.force_login(self.mahasiswa)

        response = self.client.get(reverse("pencarian_pencocokan"))

        self.assertEqual(response.status_code, 403)

    def test_tamu_diarahkan_ke_halaman_login(self):
        response = self.client.get(reverse("pencarian_pencocokan"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('pencarian_pencocokan')}",
            fetch_redirect_response=False,
        )


class PencarianBarangTest(DasarPencocokanTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.security)

    def test_filter_kata_kunci_mencakup_nama_deskripsi_dan_ciri(self):
        response = self.client.get(reverse("pencarian_pencocokan"), {"q": "gagang hitam"})

        self.assertContains(response, "Payung biru motif garis")
        self.assertNotContains(response, "Botol minum hitam")

    def test_filter_jenis_lokasi_dan_tanggal(self):
        response_jenis = self.client.get(
            reverse("pencarian_pencocokan"), {"jenis": BarangTemuan.Jenis.LAINNYA}
        )
        self.assertContains(response_jenis, "Botol minum hitam")
        self.assertNotContains(response_jenis, "Payung biru motif garis")

        response_lokasi = self.client.get(
            reverse("pencarian_pencocokan"), {"lokasi": "Kantin"}
        )
        self.assertContains(response_lokasi, "Botol minum hitam")
        self.assertNotContains(response_lokasi, "Payung biru motif garis")

        response_tanggal = self.client.get(
            reverse("pencarian_pencocokan"),
            {"tanggal": timezone.localdate().isoformat()},
        )
        self.assertContains(response_tanggal, "Payung biru motif garis")
        self.assertContains(response_tanggal, "Botol minum hitam")

    def test_barang_yang_sudah_diserahkan_tidak_muncul_sebagai_kandidat(self):
        self.barang_lain.status = BarangTemuan.Status.DISERAHKAN
        self.barang_lain.save(update_fields=["status"])

        response = self.client.get(
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk})
        )

        self.assertContains(response, "Payung biru motif garis")
        self.assertNotContains(response, "Botol minum hitam")


class PencocokanManualTest(DasarPencocokanTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.security)

    def test_kontak_pemilik_hanya_tampil_setelah_pencocokan(self):
        sebelum = self.client.get(
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk})
        )
        self.assertNotContains(sebelum, self.mahasiswa.kontak)

        response = self.client.post(
            reverse("cocokkan_barang", kwargs={"pk": self.laporan.pk}),
            {"barang_id": self.barang.pk, "catatan": "Sesuai ciri dan lokasi."},
        )

        self.assertRedirects(
            response,
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk}),
            fetch_redirect_response=False,
        )
        self.laporan.refresh_from_db()
        self.barang.refresh_from_db()
        self.assertEqual(self.laporan.status, LaporanKehilangan.Status.COCOK)
        self.assertEqual(self.barang.status, BarangTemuan.Status.DIPROSES)
        self.assertTrue(
            Pencocokan.objects.filter(
                laporan=self.laporan,
                barang=self.barang,
                status=Pencocokan.Status.AKTIF,
                catatan="Sesuai ciri dan lokasi.",
            ).exists()
        )

        sesudah = self.client.get(
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk})
        )
        self.assertContains(sesudah, self.mahasiswa.kontak)
        self.assertContains(sesudah, "Pencocokan aktif")
        self.assertContains(sesudah, "Security Cocok")

    def test_barang_yang_sudah_dicocokkan_tidak_muncul_sebagai_kandidat_lain(self):
        buat_pencocokan(
            None, self.laporan, self.barang, self.security, "Pencocokan pertama."
        )
        laporan_lain = LaporanKehilangan.objects.create(
            pelapor=self.mahasiswa,
            nama_barang="Payung biru",
            jenis=LaporanKehilangan.Jenis.AKSESORIS,
            deskripsi="Payung hilang di lobi.",
            lokasi="Gedung A",
            tanggal_kehilangan=timezone.localdate(),
            ciri_ciri="Biru.",
        )

        response = self.client.get(
            reverse("detail_pencocokan", kwargs={"pk": laporan_lain.pk})
        )

        self.assertNotContains(response, "Payung biru motif garis")
        self.assertContains(response, "Botol minum hitam")

    def test_laporan_dan_barang_tidak_bisa_dicocokkan_dua_kali(self):
        buat_pencocokan(None, self.laporan, self.barang, self.security)
        laporan_lain = LaporanKehilangan.objects.create(
            pelapor=self.mahasiswa,
            nama_barang="Payung biru",
            jenis=LaporanKehilangan.Jenis.AKSESORIS,
            deskripsi="Payung hilang di lobi.",
            lokasi="Gedung A",
            tanggal_kehilangan=timezone.localdate(),
            ciri_ciri="Biru.",
        )

        response = self.client.post(
            reverse("cocokkan_barang", kwargs={"pk": self.laporan.pk}),
            {"barang_id": self.barang_lain.pk},
        )
        self.assertRedirects(
            response,
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk}),
            fetch_redirect_response=False,
        )
        self.assertEqual(Pencocokan.objects.filter(status=Pencocokan.Status.AKTIF).count(), 1)

        response = self.client.post(
            reverse("cocokkan_barang", kwargs={"pk": laporan_lain.pk}),
            {"barang_id": self.barang.pk},
        )
        self.assertRedirects(
            response,
            reverse("detail_pencocokan", kwargs={"pk": laporan_lain.pk}),
            fetch_redirect_response=False,
        )
        self.assertEqual(Pencocokan.objects.filter(status=Pencocokan.Status.AKTIF).count(), 1)

    def test_pencocokan_dapat_dibatalkan_untuk_pencocokan_ulang(self):
        buat_pencocokan(None, self.laporan, self.barang, self.security)

        response = self.client.post(
            reverse("batalkan_pencocokan", kwargs={"pk": self.laporan.pk}),
            {"alasan": "Ada barang temuan baru yang lebih sesuai."},
        )

        self.assertRedirects(
            response,
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk}),
            fetch_redirect_response=False,
        )
        pencocokan = Pencocokan.objects.get()
        self.assertEqual(pencocokan.status, Pencocokan.Status.DIBATALKAN)
        self.assertIsNotNone(pencocokan.dibatalkan_pada)
        self.assertIn("Dibatalkan", pencocokan.catatan)
        self.laporan.refresh_from_db()
        self.barang.refresh_from_db()
        self.assertEqual(self.laporan.status, LaporanKehilangan.Status.MENUNGGU)
        self.assertEqual(self.barang.status, BarangTemuan.Status.TERSIMPAN)

        self.client.post(
            reverse("cocokkan_barang", kwargs={"pk": self.laporan.pk}),
            {"barang_id": self.barang_lain.pk},
        )
        self.laporan.refresh_from_db()
        self.assertEqual(self.laporan.status, LaporanKehilangan.Status.COCOK)
        self.assertEqual(Pencocokan.objects.filter(status=Pencocokan.Status.AKTIF).count(), 1)

    def test_tandai_belum_ditemukan_mengubah_status_menjadi_menunggu(self):
        response = self.client.post(
            reverse("tandai_belum_cocok", kwargs={"pk": self.laporan.pk})
        )

        self.assertRedirects(
            response,
            reverse("detail_pencocokan", kwargs={"pk": self.laporan.pk}),
            fetch_redirect_response=False,
        )
        self.laporan.refresh_from_db()
        self.assertEqual(self.laporan.status, LaporanKehilangan.Status.MENUNGGU)
        self.assertTrue(
            LogAktivitas.objects.filter(
                aksi="status_laporan_diperbarui", keterangan__contains="Menunggu"
            ).exists()
        )

    def test_halaman_pencarian_menampilkan_pencocokan_aktif_dan_kontak(self):
        buat_pencocokan(None, self.laporan, self.barang, self.security)

        response = self.client.get(reverse("pencarian_pencocokan"))

        self.assertContains(response, "Pencocokan aktif")
        self.assertContains(response, "Sudah dicocokkan")
        self.assertContains(response, self.mahasiswa.kontak)

    def test_pencocokan_dan_pembatalan_tercatat_di_log_aktivitas(self):
        buat_pencocokan(None, self.laporan, self.barang, self.security)
        self.assertTrue(
            LogAktivitas.objects.filter(
                pengguna=self.security, aksi="pencocokan_dibuat"
            ).exists()
        )

        self.client.post(reverse("batalkan_pencocokan", kwargs={"pk": self.laporan.pk}))
        self.assertTrue(
            LogAktivitas.objects.filter(
                pengguna=self.security, aksi="pencocokan_dibatalkan"
            ).exists()
        )
