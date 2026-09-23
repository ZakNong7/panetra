# 🥬 PANETRA — Decision Intelligence for Perishable Produce

> **Karya Inovasi Duluin Innovation Summit 2026**  
> **Kategori D: Vertical SaaS (Industry-Specific)**  
> **Track 4.4: Perishable Supply Chain Decision Intelligence**  
> **Tim Pengusul:** Ahmad Zakky Nurfauzan, Abieza Febrian Mahardika, Bunga Siti Sa’diyah (Universitas Logistik dan Bisnis Internasional - ULBI)

---

## 📌 Ringkasan Sistem

Panetra adalah sistem *Decision Intelligence Layer* berbasis optimasi matematis **MILP (*Mixed Integer Linear Programming*)** yang dirancang khusus untuk Distribution Center (DC) dan agregator produk segar di Indonesia.

Sistem ini memecahkan dilema harian alokasi produk mudah rusak:
1. **Mencegah Food Loss:** Mengalihkan stok yang mendekati batas simpan (*Remaining Shelf Life* / RSL kritis) ke kanal alternatif seperti industri pengolahan pangan (*Proactive Salvage Allocation*).
2. **Mencegah Penolakan di Dermaga (*Rejection-at-Dock*):** Memastikan syarat mutu grade ($g_i \ge G_j$), batas minimal RSL ($l_i \ge L_j$), dan rasio minimum pemenuhan ($\theta_j D_j$) terpenuhi sebelum barang dikirim.
3. **Membuktikan Nilai Penghematan (*Value Protected*):** Mengungguli aturan FEFO/FIFO tradisional hingga **>90% pengurangan food loss**, menyelamatkan jutaan rupiah nilai inventaris per hari.

---

## 🛠️ Tech Stack & Arsitektur

* **Core Solver:** Python 3.11+, PuLP, CBC Solver (Coin-or branch and cut).
* **Backend API:** FastAPI (Asynchronous Python) + Pydantic v2.
* **Frontend Dashboard:** HTML5, Tailwind CSS, Lucide Icons, Chart.js.
* **Pengujian:** Pytest (12 unit & integration tests).

---

## 🚀 Panduan Menjalankan Sistem

### 1. Prasyarat
Pastikan Python 3.10+ telah terinstal di komputer Anda.

### 2. Aktivasi Virtual Environment & Instalasi Dependensi
```bash
cd Code
python3 -m venv .venv
source .venv/bin/activate  # Di Linux/macOS
# atau: .venv\Scripts\activate  (Di Windows)

pip install -r requirements.txt
```

### 3. Menjalankan Dashboard Web & API
Cukup jalankan satu perintah:
```bash
python run.py
```
* **Dashboard Antarmuka Web:** Buka browser di [http://localhost:8000](http://localhost:8000)
* **Dokumentasi Interaktif API (Swagger):** Buka di [http://localhost:8000/docs](http://localhost:8000/docs)

### 4. Menjalankan Simulasi Komparasi (Benchmark vs FEFO) di Terminal
```bash
python core/benchmark.py
```

### 5. Menjalankan Seluruh Pengujian Otomatis (Unit Tests)
```bash
pytest tests/ -v
```

---

## 📊 Hasil Pengujian Performa (Benchmark)

Pada simulasi skenario DC hortikultura harian (18 batch komoditas, 12 pesanan pelanggan B2B):
* **Kecepatan Solver:** ~500 - 650 ms (*sub-second response*).
* **Kerugian Food Loss FEFO Tradisional:** Rp 5.870.000 (300 kg).
* **Kerugian Food Loss Panetra MILP:** Rp 550.000 (100 kg).
* **Total Value Protected Harian:** **Rp 5.320.000 / hari** (~Rp 1,59 Miliar / tahun untuk 1 DC).
* **Persentase Pengurangan Food Loss:** **90.6%**.
