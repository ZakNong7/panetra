"""
PANETRA Cold-Chain Storage & Shelf-Life Zoning Advisor (Fokus 5 Sayuran Inti).

Membaca langsung dataset parameter pascapanen terstruktur pada:
  panetra/data/postharvest_vegetables.json
Referensi ilmiah resmi:
  - USDA Agriculture Handbook No. 66 (Gross, Wang, & Saltveit, 2016)
  - UC Davis Postharvest Technology Center Produce Facts
  - FAO / Kitinoja & Kader (2003)
  - Balitsa Lembang & BB Pascapanen, Kementerian Pertanian RI

Prioritas pencocokan profil:
  1. Master SKU kustom dari database (product_skus dengan min_temp_c & max_temp_c)
  2. Dataset pascapanen resmi 5 sayuran inti (Kubis, Wortel, Tomat, Cabai, Kentang)
  3. Profil produk olahan/kemasan sayuran internal (Fresh-Cut & Saus/Pasta FG)
  4. Fallback aman Zona Sejuk Umum (4–8°C) untuk komoditas sayuran baru tanpa profil kustom
"""
import json
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel

from core.models import Batch

DATA_JSON_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "data", "postharvest_vegetables.json")
)


class StorageRecommendation(BaseModel):
    batch_id: str
    commodity: str
    sku_code: str = ""
    lot_number: str = ""
    rsl: int
    qc_status: str
    current_zone: str
    zona_id: str = "ZONA_UMUM"
    ideal_zone: str
    temp_range_c: str
    min_temp_c: float
    max_temp_c: float
    humidity_rh: str
    rack_position: str
    ethylene_role: str  # "Producer" | "Sensitive" | "Neutral"
    ethylene_compatible: bool = True
    zone_status: str    # "Sesuai" | "Pindah Zona" | "Karantina QC"
    scientific_name: str = ""
    critical_temp_note: str = ""
    shelf_life_comparison: str = ""
    storage_tip: str
    shelf_life_note: str
    profile_source: str = "USDA HB 66 / UC Davis / FAO / Balitsa"


class StoragePlanSummary(BaseModel):
    total_batches: int
    zone_counts: Dict[str, int]
    mismatch_count: int
    quarantine_count: int
    ethylene_warnings: List[str]
    recommendations: List[StorageRecommendation]


# Kata kunci pencocokan untuk 5 sayuran inti terhadap ID di postharvest_vegetables.json
_VEGETABLE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "kubis": ("kubis", "kol", "cabbage"),
    "wortel": ("wortel", "carrot"),
    "tomat": ("tomat", "tomato"),
    "cabai": ("cabai", "cabe", "chili", "pepper", "rawit"),
    "kentang": ("kentang", "potato"),
}

_ZONE_DISPLAY: Dict[str, str] = {
    "ZONA_1_DINGIN_BEBAS_ETILEN": "Zona 1: Dingin Bebas Etilen (0–1°C)",
    "ZONA_2_SEJUK": "Zona 2: Sejuk (4–10°C)",
    "ZONA_3_SEDANG_PENGHASIL_ETILEN": "Zona 3: Sedang Penghasil Etilen (10–15°C)",
}


@lru_cache(maxsize=1)
def load_postharvest_catalog() -> Dict[str, Any]:
    """Muat katalog parameter pascapanen 5 sayuran resmi dari JSON."""
    with open(DATA_JSON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _format_temp_range(min_c: float, max_c: float) -> str:
    mn_s = f"{min_c:.0f}" if float(min_c).is_integer() else f"{min_c:.1f}"
    mx_s = f"{max_c:.0f}" if float(max_c).is_integer() else f"{max_c:.1f}"
    return f"{mn_s}–{mx_s}°C"


def _build_vegetable_profile(item: Dict[str, Any]) -> Dict[str, Any]:
    """Konversi 1 entri JSON pascapanen resmi menjadi profil rekomendasi terstruktur."""
    suhu = item["suhu_penyimpanan_c"]
    rh = item["kelembapan_relatif_rh_persen"]
    eth = item["etilen"]
    umur = item["umur_simpan_hari"]

    mn = float(suhu["optimal_min"])
    mx = float(suhu["optimal_max"])
    zona_id = item["zona_simpan_rekomendasi"]

    # Tentukan peran etilen: klimakterik/produksi sedang-tinggi = Producer, sensitif/tidak kompatibel = Sensitive, lainnya Neutral
    prod_low = eth["tingkat_produksi"].lower()
    sens_low = eth["sensitivitas"].lower()
    eth_compat = bool(eth.get("kompatibel_dengan_penghasil_etilen", True))
    if item.get("klimakterik") or "tinggi" in prod_low or "sedang" in prod_low:
        eth_role = "Producer"
    elif "tinggi" in sens_low or "sensitif" in sens_low or "sedang" in sens_low:
        eth_role = "Sensitive"
    else:
        eth_role = "Neutral"

    # Ringkasan perbandingan umur simpan: suhu ruang vs cold storage lokal vs optimal
    details = umur.get("detail_per_kondisi", [])
    ruang_txt = ""
    lokal_txt = ""
    for d in details:
        kond = d["kondisi"].lower()
        if "suhu ruang" in kond:
            ruang_txt = f"Suhu ruang {d['min_hari']}–{d['max_hari']}h"
        elif "lokal" in kond:
            lokal_txt = f"Cold storage lokal {d['min_hari']}–{d['max_hari']}h"
    opt_txt = f"Optimal {umur['optimal_min']}–{umur['optimal_max']}h"
    comp_parts = [p for p in (ruang_txt, lokal_txt, opt_txt) if p]
    shelf_comp = " → ".join(comp_parts)

    batas = suhu.get("batas_bawah_kritis_c")
    if batas is not None:
        batas_str = f"{batas:g}".replace(".", ",")
        crit_note = f"Batas bawah kritis: {batas_str}°C. {suhu['catatan_suhu']}"
    else:
        crit_note = suhu["catatan_suhu"]

    # Nama zona spesifik per komoditas agar kentang/cabai mencerminkan rentang persisnya
    if item["id"] == "kentang":
        ideal_zone = "Zona 2: Sejuk Gelap (4–10°C)"
    elif item["id"] == "cabai":
        ideal_zone = "Zona 2: Sejuk Berventilasi (7–10°C)"
    else:
        ideal_zone = _ZONE_DISPLAY.get(zona_id, f"{zona_id} ({_format_temp_range(mn, mx)})")

    return {
        "zona_id": zona_id,
        "ideal_zone": ideal_zone,
        "min_temp_c": mn,
        "max_temp_c": mx,
        "humidity_rh": f"{rh['optimal_min']}–{rh['optimal_max']}%",
        "ethylene_role": eth_role,
        "ethylene_compatible": eth_compat,
        "ethylene_impact": eth.get("dampak_paparan", ""),
        "scientific_name": item.get("nama_ilmiah", ""),
        "critical_temp_note": crit_note,
        "shelf_life_comparison": shelf_comp,
        "storage_tip": f"{item['penanganan_khusus']} ({crit_note})",
        "shelf_life_note": f"{shelf_comp}. Dampak etilen: {eth['dampak_paparan']}",
        "profile_source": "USDA HB 66 / UC Davis / FAO / Balitsa",
    }


def _match_custom_sku(
    batch: Batch,
    custom_skus: Optional[List[Dict[str, Any]]],
) -> Optional[Dict[str, Any]]:
    """Prioritas 1: Cocokkan batch dengan Master SKU kustom di DB yang memiliki profil suhu sendiri."""
    if not custom_skus:
        return None

    configured = [
        s for s in custom_skus
        if s.get("min_temp_c") is not None and s.get("max_temp_c") is not None
    ]
    if not configured:
        return None

    b_sku = (batch.sku_code or "").strip().lower()
    b_name = (batch.commodity or "").strip().lower()

    matched = None
    if b_sku:
        for s in configured:
            if (s.get("sku_code") or "").strip().lower() == b_sku:
                matched = s
                break
    if matched is None and b_name:
        for s in configured:
            if (s.get("name") or "").strip().lower() == b_name:
                matched = s
                break
    if matched is None and b_name:
        for s in configured:
            s_name = (s.get("name") or "").strip().lower()
            if len(s_name) >= 3 and (s_name in b_name or b_name in s_name):
                matched = s
                break

    if matched is None:
        return None

    mn = float(matched["min_temp_c"])
    mx = float(matched["max_temp_c"])
    if mn > mx:
        mn, mx = mx, mn
    temp_str = _format_temp_range(mn, mx)
    zone = (matched.get("ideal_zone") or "").strip() or f"Zona Khusus ({temp_str})"
    rh = (matched.get("humidity_rh") or "").strip() or "90–95%"
    eth = matched.get("ethylene_role") or "Neutral"
    if eth not in ("Producer", "Sensitive", "Neutral"):
        eth = "Neutral"
    tip = (matched.get("storage_tip") or "").strip() or (
        f"Simpan pada {zone} ({temp_str}, RH {rh}) dengan sirkulasi udara merata dan rotasi berdasarkan RSL."
    )
    note = (matched.get("shelf_life_note") or "").strip() or (
        f"Profil suhu kustom dari Master SKU ({matched.get('sku_code', '-')}) untuk memaksimalkan masa umur simpan sayuran."
    )
    return {
        "zona_id": "ZONA_CUSTOM_DB",
        "ideal_zone": zone,
        "min_temp_c": mn,
        "max_temp_c": mx,
        "humidity_rh": rh,
        "ethylene_role": eth,
        "ethylene_compatible": eth != "Sensitive",
        "ethylene_impact": "",
        "scientific_name": "",
        "critical_temp_note": "",
        "shelf_life_comparison": f"Standar SKU: {matched.get('shelf_life_days', '-')} hari",
        "storage_tip": tip,
        "shelf_life_note": note,
        "profile_source": "Master SKU (DB)",
    }


def _match_profile(batch: Batch) -> Dict[str, Any]:
    """Prioritas 2–4: Cocokkan batch terhadap katalog resmi 5 sayuran (JSON) & olahan sayur internal."""
    text = f"{batch.commodity} {batch.sku_code or ''}".lower()

    # Produk jadi olahan/kemasan sayur (Mode ERP Pengolahan Sayuran)
    if batch.material_type == "FG" and any(k in text for k in ("saus", "pasta")):
        return {
            "zona_id": "ZONA_FG_AMBIENT",
            "ideal_zone": "FG-Ambient Sayur Olahan (18–25°C)",
            "min_temp_c": 18.0,
            "max_temp_c": 25.0,
            "humidity_rh": "55–65%",
            "ethylene_role": "Neutral",
            "ethylene_compatible": True,
            "ethylene_impact": "",
            "scientific_name": "Olahan Tomat/Cabai Tersterilisasi",
            "critical_temp_note": "Hindari paparan sinar matahari langsung dan area lembap.",
            "shelf_life_comparison": "Produk tersterilisasi stabil 21–30 hari pada 18–25°C",
            "storage_tip": "Simpan di rak kering FG-Ambient beralas palet, jauh dari panas langsung & sinar matahari.",
            "shelf_life_note": "Produk saus/pasta tomat-cabai tersterilisasi stabil pada suhu ruang terkontrol 18–25°C.",
            "profile_source": "Standar Olahan Sayur PANETRA",
        }

    if batch.material_type == "FG" and any(k in text for k in ("fresh-cut", "sayur sop", "paket sayur", "salad")):
        return {
            "zona_id": "ZONA_1_DINGIN_BEBAS_ETILEN",
            "ideal_zone": "Zona 1: Chiller Fresh-Cut (0–2°C)",
            "min_temp_c": 0.0,
            "max_temp_c": 2.0,
            "humidity_rh": "95–98%",
            "ethylene_role": "Sensitive",
            "ethylene_compatible": False,
            "ethylene_impact": "Sayuran potong (wortel, kubis) sangat sensitif etilen & cepat menguning/pahit.",
            "scientific_name": "Campuran Sayuran Segar Potong (Wortel, Kubis, Kentang)",
            "critical_temp_note": "Wajib rantai dingin ketat 0–2°C tanpa putus untuk menekan respirasi jaringan terpotong.",
            "shelf_life_comparison": "Suhu ruang 1–2h → Chiller 0–2°C (kemasan MAP) 5–7h",
            "storage_tip": "Simpan di Zona 1 Chiller Fresh-Cut (0–2°C, RH 95–98%) dan jauhkan dari Tomat matang.",
            "shelf_life_note": "Pendinginan 0–2°C + pemisahan etilen mempertahankan kerenyahan paket sayur potong hingga 7 hari.",
            "profile_source": "USDA HB 66 / UC Davis (Fresh-Cut)",
        }

    # Cocokkan terhadap 5 sayuran inti dari data/postharvest_vegetables.json
    catalog = load_postharvest_catalog()
    by_id = {item["id"]: item for item in catalog.get("komoditas", [])}
    for veg_id, keywords in _VEGETABLE_KEYWORDS.items():
        if any(k in text for k in keywords) and veg_id in by_id:
            return _build_vegetable_profile(by_id[veg_id])

    # Fallback aman untuk sayuran lain yang belum didaftarkan di Master SKU DB
    return {
        "zona_id": "ZONA_SEJUK_UMUM",
        "ideal_zone": "Zona Sejuk Sayuran Umum (4–8°C)",
        "min_temp_c": 4.0,
        "max_temp_c": 8.0,
        "humidity_rh": "90–95%",
        "ethylene_role": "Neutral",
        "ethylene_compatible": True,
        "ethylene_impact": "",
        "scientific_name": "",
        "critical_temp_note": "Tambahkan profil spesifik via '+ Tambah Komoditas & Suhu' bila sayuran baru masuk.",
        "shelf_life_comparison": "Pendinginan terkontrol 4–8°C untuk menekan susut bobot",
        "storage_tip": "Simpan di Zona Sejuk Sayuran (4–8°C, RH 90–95%) dengan sirkulasi udara merata dan rotasi berdasarkan RSL.",
        "shelf_life_note": "Gunakan tombol '+ Tambah Komoditas & Suhu' agar parameter suhu pascapanen sayuran baru tersimpan permanen di DB.",
        "profile_source": "Default Sayuran",
    }


def _slotting_position(batch: Batch) -> str:
    if batch.qc_status != "Passed":
        return f"Area Karantina Terpisah ({batch.qc_status}) — Dilarang Masuk Rak Jual/Produksi"
    if batch.rsl <= 2:
        return "Rak Depan / Fast-Picking (Prioritas Keluar Hari Ini / Salvage)"
    if batch.rsl <= 4:
        return "Rak Tengah (Siap Rotasi Besok / Evaluasi Olahan)"
    return "Rak Belakang / Cadangan (Safe Carry-Over)"


def _zone_matches(current_zone: str, ideal_zone: str, zona_id: str, qc_status: str) -> str:
    cur = (current_zone or "").lower()
    if qc_status != "Passed":
        return "Karantina QC"
    if not cur or cur in ("general", "main", "gudang"):
        return "Pindah Zona"
    ideal_low = ideal_zone.lower()
    ideal_base = ideal_low.split("(")[0].strip()
    if ideal_base and (ideal_base in cur or cur in ideal_low):
        return "Sesuai"
    if zona_id == "ZONA_1_DINGIN_BEBAS_ETILEN" and ("zona-1" in cur or "zona 1" in cur or "dingin" in cur or "chiller-1" in cur or "chiller-sayur" in cur or "chiller-fresh" in cur):
        return "Sesuai"
    if zona_id == "ZONA_2_SEJUK" and ("zona-2" in cur or "zona 2" in cur or "sejuk" in cur or "cool" in cur):
        return "Sesuai"
    if zona_id == "ZONA_3_SEDANG_PENGHASIL_ETILEN" and ("zona-3" in cur or "zona 3" in cur or "sedang" in cur or "etilen" in cur):
        return "Sesuai"
    if "ambient" in ideal_low and "ambient" in cur:
        return "Sesuai"
    return "Pindah Zona"


def build_storage_plan(
    batches: List[Batch],
    custom_skus: Optional[List[Dict[str, Any]]] = None,
) -> StoragePlanSummary:
    """Bangun rencana tata letak rak, zona suhu ideal, dan peringatan konflik etilen berbasis data pascapanen 5 sayuran."""
    recs: List[StorageRecommendation] = []
    zone_counts: Dict[str, int] = {}
    mismatch_count = 0
    quarantine_count = 0
    zone_eth_roles: Dict[str, set] = {}

    for b in batches:
        prof = _match_custom_sku(b, custom_skus) or _match_profile(b)
        ideal_zone = prof["ideal_zone"]
        zona_id = prof["zona_id"]
        if b.qc_status != "Passed":
            ideal_zone = "Quarantine-Q1 (Terpisah)"
            zona_id = "ZONA_KARANTINA_QC"
            quarantine_count += 1

        rack = _slotting_position(b)
        z_status = _zone_matches(b.warehouse_zone, ideal_zone, zona_id, b.qc_status)
        if z_status == "Pindah Zona":
            mismatch_count += 1

        zone_counts[ideal_zone] = zone_counts.get(ideal_zone, 0) + 1
        cur_z = (b.warehouse_zone or "General").strip()
        if b.qc_status == "Passed":
            zone_eth_roles.setdefault(cur_z, set()).add(
                (prof["ethylene_role"], prof["ethylene_compatible"], b.commodity)
            )

        recs.append(StorageRecommendation(
            batch_id=b.id,
            commodity=b.commodity,
            sku_code=b.sku_code or "",
            lot_number=b.lot_number or "",
            rsl=b.rsl,
            qc_status=b.qc_status,
            current_zone=cur_z,
            zona_id=zona_id,
            ideal_zone=ideal_zone,
            temp_range_c=_format_temp_range(prof["min_temp_c"], prof["max_temp_c"]),
            min_temp_c=prof["min_temp_c"],
            max_temp_c=prof["max_temp_c"],
            humidity_rh=prof["humidity_rh"],
            rack_position=rack,
            ethylene_role=prof["ethylene_role"],
            ethylene_compatible=prof["ethylene_compatible"],
            zone_status=z_status,
            scientific_name=prof["scientific_name"],
            critical_temp_note=prof["critical_temp_note"],
            shelf_life_comparison=prof["shelf_life_comparison"],
            storage_tip=prof["storage_tip"],
            shelf_life_note=prof["shelf_life_note"],
            profile_source=prof["profile_source"],
        ))

    # Cek konflik etilen di zona penyimpanan saat ini (Producer vs Sensitive / tidak kompatibel etilen)
    ethylene_warnings: List[str] = []
    for zname, entries in sorted(zone_eth_roles.items()):
        producers = sorted({name for role, _compat, name in entries if role == "Producer"})
        sensitives = sorted({name for role, compat, name in entries if role == "Sensitive" or (role != "Producer" and not compat)})
        if producers and sensitives:
            ethylene_warnings.append(
                f"Zona '{zname}': {', '.join(producers)} (penghasil etilen / Zona 3) berada satu zona dengan "
                f"{', '.join(sensitives)} (sensitif etilen). Wajib dipisah agar tidak memicu penguningan daun (kubis) atau rasa pahit isocoumarin (wortel)."
            )

    return StoragePlanSummary(
        total_batches=len(batches),
        zone_counts=zone_counts,
        mismatch_count=mismatch_count,
        quarantine_count=quarantine_count,
        ethylene_warnings=ethylene_warnings,
        recommendations=recs,
    )
