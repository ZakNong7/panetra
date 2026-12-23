# Dataset Kaggle Tervalidasi (ETL Deterministik untuk PANETRA & Supabase)

Seluruh file di folder ini diturunkan langsung dari 3 arsip Kaggle tanpa mengarang angka:

- **Tanggal Snapshot Referensi (`rsl`):** `2025-02-01` (`rsl = Expiration_Date - 2025-02-01`).
- **Penyaringan Kualitas & Kronologi:** Hanya komoditas mudah rusak (`Fruits & Vegetables`, `Dairy`, `Seafood`, `Bakery`, `Beverages`) dengan `Date_Received <= 2025-02-01 < Expiration_Date`, `1 <= rsl <= 28` hari, dan menyaring outlier harga ekstrem (`$98.43`).
- **Konversi Kurs Baku:** `1 USD = Rp 16,000`.
- **Aturan Status QC:** `Status == Active / Backordered -> Passed`; `Status == Discontinued -> Hold` (ditahan agar tidak terkirim).

## Berkas Hasil & Urutan Import
1. `product_skus_kaggle.csv` (**38 SKU unik**) -> Import ke tabel Supabase `product_skus`.
2. `work_centers_kaggle.csv` (**5 mesin `M01..M05`** hasil agregasi 1.000 baris `hybrid_manufacturing_categorical.csv`) -> Import ke tabel Supabase `work_centers`.
3. `batches_perishable_kaggle.csv` (**47 lot batch** dari `Grocery_Inventory_and_Sales_Dataset.csv`) -> Upload di Web **Upload Stok** PANETRA atau Import ke tabel Supabase `batches`.
4. `customer_orders_kaggle.csv` (**32 pesanan pelanggan** dari `CUSTOMER_COMPANY.csv` + `Sales_Volume`) -> Upload di Web **Kelola Pesanan** PANETRA atau Import ke tabel Supabase `customer_orders`.
