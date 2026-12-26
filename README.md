# ffws-surakarta-bmkg

Informasi hujan BMKG untuk Jalur B dashboard FFWS Surakarta, dan satu uji prakiraan hujan dalam mm.

## Isi
| Berkas | Fungsi | Jadwal |
|---|---|---|
| `ambil_bmkg.py`, `.github/workflows/bmkg.yml` | Prakiraan 3 hari (kategori) untuk Manahan, Sewu, Joyosuran, Serengan, Karangasem; peringatan dini Jawa Tengah yang poligonnya mengenai Kota Surakarta | Tiap 20 menit |
| `ambil_openmeteo_2024.py`, `.github/workflows/uji_openmeteo.yml` | Prakiraan hujan per jam (mm) di titik Gandekan, 1 Maret - 26 Juli 2024, untuk diuji terhadap penakar | Sekali, dijalankan manual |

Hasil disimpan di cabang `data`: `bmkg_surakarta.json` dan `openmeteo_gandekan_2024.csv`.

## Memasang (sekali saja)
1. Masuk ke GitHub dengan akun Rotech. Buat repositori baru bernama `ffws-surakarta-bmkg`, pilih **Public**.
2. Pilih **uploading an existing file**, lalu seret semua isi folder ini, termasuk folder `.github`. Tekan **Commit changes**.
3. Buka tab **Actions**. Bila ada tombol untuk mengaktifkan workflow, tekan tombol itu.
4. Pilih **bmkg-surakarta** > **Run workflow**. Tunggu sampai tanda centang hijau.
5. Pilih **uji-openmeteo-2024** > **Run workflow**. Cukup satu kali.

Tidak ada login, kata sandi, atau Secrets yang perlu diisi.

Bila langkah "Simpan ke cabang data" gagal karena izin: Settings > Actions > General > Workflow permissions > **Read and write permissions** > Save, lalu jalankan lagi.

## Aturan
- Kategori BMKG tidak diubah menjadi mm, tidak memilih skenario genangan, dan tidak mengubah status siaga.
- Kecamatan dianggap terkena peringatan bila titik satu kelurahan wakilnya berada di dalam poligon BMKG.
- Bila BMKG gagal dibaca, isi terakhir dipertahankan dan dashboard menandainya TERLAMBAT.

## Sumber data
- BMKG (Badan Meteorologi, Klimatologi, dan Geofisika), https://www.bmkg.go.id/data. Nama BMKG wajib dicantumkan; batas 60 permintaan per menit.
- Open-Meteo.com, https://open-meteo.com/en/terms, lisensi CC BY 4.0. Layanan gratis hanya untuk pemakaian nonkomersial.
