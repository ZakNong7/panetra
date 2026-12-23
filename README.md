# PANETRA v2.0 — Perishable Vegetable Decision Intelligence & Hybrid ERP

> **Proyek 2 — CRUD & Code Coverage (D4 Teknik Informatika ULBI)**  
> **Fokus Komoditas:** 5 Sayuran Inti (Kubis, Wortel, Tomat, Cabai, Kentang)  
> **Kelompok 7 (D4_TI 2B):** Tesal Slamet Mulyanardi (714250018) & Abieza Febrian Mahardika (714250049)  
> **Dosen Pembimbing:** Roni Habibi, S.Kom., M.T.

---

## Ringkasan Sistem

PANETRA adalah platform *Prescriptive Decision Intelligence* berbasis **Mixed-Integer Linear Programming (MILP)** (`PuLP` + `HiGHS Solver`) untuk memaksimalkan masa umur simpan sayuran (*Remaining Shelf Life / RSL*) dan menekan kerugian *food loss*:

1. **Mode Distribution Center Sayuran (`agro_dc` — Default):** Optimasi alokasi harian 5 sayuran inti (**Tomat Roma, Cabai Merah, Wortel Brastagi, Kubis Hijau, Kentang Granola**) dengan **Anti-Rejection Shield** ($\theta_j$), batasan tonase & kubikasi armada, serta *Proactive Salvage Allocation*.
2. **Mode Pengolahan & Kemas Sayur ERP (`manufacturing_fnb`):** Optimasi alokasi bahan baku 5 sayuran menjadi **Paket Sayur Sop Fresh-Cut 1kg**, **Saus Sambal Tomat-Cabai 1kg**, dan **Pasta Tomat B2B** berbasis **Bill of Materials (BOM)**, **Work Order**, kapasitas **Work Center**, serta **QC Hold/Quarantine Guardrail**.
3. **Cold-Chain Storage & Shelf-Life Zoning Advisor (`core/storage_advisor.py`):** Rekomendasi suhu ideal (`°C`), kelembapan (`RH %`), posisi rak (*slotting*), batas *chilling injury*, dan deteksi konflik gas etilen merujuk `data/postharvest_vegetables.json` (**USDA Handbook 66 (2016), UC Davis Produce Facts, FAO (2003), Balitsa/BB Pascapanen Kementan RI**) + CRUD **Master SKU Suhu Kustom** langsung dari dashboard web.
4. **Persistensi CRUD Relasional (`Supabase PostgreSQL` + `SQLite`):** 13 tabel relasional (`db/migrations/001–004`) dengan Row Level Security (RLS), tipe `numeric(15,2)`, dan fallback SQLite terisolasi untuk pengujian otomatis.

---

## Tech Stack
- **Core Solver:** Python 3.12+/3.14, PuLP 4.3, HiGHS (`highspy`)
- **Backend API:** FastAPI + Pydantic v2 + OpenAPI Swagger (`/docs`)
- **Database Persistence:** PostgreSQL (Supabase `panetra-db`) & SQLite
- **Frontend Dashboard:** HTML5, Tailwind CSS, Chart.js, Lucide Icons
- **Automated Testing & Coverage:** `pytest` (**31 passed, 0 failed**) + `pytest-cov` (**96.87% coverage**)

---

## Cara Menjalankan Lokal

```powershell
# 1. Aktifkan virtual environment & install dependensi
.\.venv\Scripts\activate
pip install -r requirements.txt

# 2. Siapkan .env (lihat .env.example) lalu jalankan server
python run.py
# Dashboard: http://localhost:8000 | API Docs: http://localhost:8000/docs

# 3. Jalankan pengujian otomatis & code coverage
pytest tests/ -v --cov=api --cov=core --cov=db --cov-report=term-missing --cov-report=html
```

---

## Deploy Online (Gratis via Render.com)

1. Push folder `panetra/` ke repository GitHub kamu sendiri (`.env` otomatis diabaikan oleh `.gitignore`).
2. Buka [render.com](https://render.com) → **New +** → **Blueprint** (atau **Web Service** dengan runtime **Docker**) → pilih repo GitHub kamu.
3. Render otomatis membaca `render.yaml` & `Dockerfile` (`python:3.12-slim`).
4. Masukkan `SUPABASE_SERVICE_ROLE_KEY` pada menu **Environment Variables** → klik **Deploy**.
5. Verifikasi live di `https://<nama-app>.onrender.com/api/health` dan `https://<nama-app>.onrender.com`.
