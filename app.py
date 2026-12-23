"""PANETRA - Dashboard manufaktur F&B (Flask).
Jalankan:  python app.py   lalu buka http://127.0.0.1:5000
Semua data disimpan di memori (data contoh). Restart server = data kembali ke awal.
"""
import time
from datetime import datetime
from flask import Flask, render_template, request, redirect, session, jsonify

app = Flask(__name__)
app.secret_key = "panetra-dev"

# ------------------------------------------------------------------ DATA CONTOH
SKU = {
    "PUR": {"nama": "Puree Mangga", "harga": 21000, "umur": 30,
            "bom": [["Mangga segar", 1.2, "kg"], ["Asam sitrat", 0.005, "kg"]]},
    "MIN": {"nama": "Minuman Mangga 1L", "harga": 25500, "umur": 180,
            "bom": [["Puree Mangga", 0.3, "kg"], ["Gula", 0.08, "kg"], ["Botol 1L", 1, "pcs"]]},
    "MLK": {"nama": "Minuman Mangga Milky", "harga": 27000, "umur": 120,
            "bom": [["Puree Mangga", 0.25, "kg"], ["Susu", 0.2, "L"], ["Botol 1L", 1, "pcs"]]},
    "SAU": {"nama": "Saus Sambal Tomat 1kg", "harga": 34000, "umur": 180,
            "bom": [["Tomat", 0.7, "kg"], ["Cabai", 0.2, "kg"], ["Gula", 0.05, "kg"]]},
    "SEL": {"nama": "Selai Mangga", "harga": 28000, "umur": 365,
            "bom": [["Puree Mangga", 0.6, "kg"], ["Gula", 0.4, "kg"], ["Pektin", 0.01, "kg"]]},
}
S = {
    "lots": [
        {"id": "M01", "sku": "PUR", "kg": 300, "hari": 6, "qc": "Released"},
        {"id": "M02", "sku": "SEL", "kg": 90, "hari": 1, "qc": "Released"},
        {"id": "M03", "sku": "SAU", "kg": 140, "hari": 3, "qc": "Released"},
        {"id": "M04", "sku": "PUR", "kg": 180, "hari": 2, "qc": "Released"},
        {"id": "M05", "sku": "MLK", "kg": 260, "hari": 12, "qc": "Released"},
        {"id": "M06", "sku": "PUR", "kg": 110, "hari": 4, "qc": "Released"},
        {"id": "M07", "sku": "SEL", "kg": 200, "hari": 18, "qc": "Released"},
        {"id": "M08", "sku": "MIN", "kg": 120, "hari": 1, "qc": "Quarantine"},
        {"id": "M09", "sku": "SAU", "kg": 500, "hari": 25, "qc": "Released"},
        {"id": "M10", "sku": "MIN", "kg": 450, "hari": 10, "qc": "Released"},
        {"id": "M11", "sku": "MIN", "kg": 220, "hari": 2, "qc": "Released"},
        {"id": "M12", "sku": "SAU", "kg": 180, "hari": 2, "qc": "Hold"},
    ],
    "orders": [
        {"id": "O-101", "cust": "Mitra Olahan Bakery", "sku": "PUR", "kg": 180, "harga": 21000, "min": 1, "status": "open"},
        {"id": "O-102", "cust": "Distributor Horeca Bandung", "sku": "MIN", "kg": 220, "harga": 25500, "min": 1, "status": "open"},
        {"id": "O-103", "cust": "Jaringan Minimarket Nasional", "sku": "MIN", "kg": 450, "harga": 31000, "min": 7, "status": "open"},
        {"id": "O-104", "cust": "PT Kuliner Nusantara", "sku": "SAU", "kg": 500, "harga": 34000, "min": 14, "status": "open"},
    ],
    "wo": [
        {"id": "WO-01", "sku": "SAU", "line": "LINE-SAUCE-01", "target": 700, "done": 700},
        {"id": "WO-02", "sku": "MLK", "line": "LINE-BEV-01", "target": 800, "done": 800},
        {"id": "WO-03", "sku": "SEL", "line": "LINE-BEV-01", "target": 200, "done": 160},
    ],
    "shipped": [],
    "log": [],
}
QC_STATUS = ["Released", "Quarantine", "Hold"]

# ------------------------------------------------------------------ LOGO (3 pilihan)
LOGOS = {
    "1": '<svg viewBox="0 0 48 48" width="34" height="34"><rect width="48" height="48" rx="12" fill="#0f3a44"/><path d="M24 9a15 15 0 1 1-15 15" fill="none" stroke="#5fd0b4" stroke-width="3.5" stroke-linecap="round"/><path d="M17 31c0-9 5-13 14-13 0 9-4 14-14 13z" fill="#fff"/></svg>',
    "2": '<svg viewBox="0 0 48 48" width="34" height="34"><rect width="48" height="48" rx="12" fill="#0f3a44"/><rect x="12" y="11" width="15" height="6" rx="3" fill="#ff8077"/><rect x="12" y="21" width="20" height="6" rx="3" fill="#ffb347"/><rect x="12" y="31" width="25" height="6" rx="3" fill="#5fd0b4"/></svg>',
    "3": '<svg viewBox="0 0 48 48" width="34" height="34"><rect width="48" height="48" rx="12" fill="#0f6e78"/><path d="M13 24h8c5 0 5-9 11-9M21 24c5 0 5 9 11 9" fill="none" stroke="#fff" stroke-width="3"/><circle cx="13" cy="24" r="4.5" fill="#fff"/><circle cx="34" cy="15" r="4.5" fill="#ffd27a"/><circle cx="34" cy="33" r="4.5" fill="#8fe3c8"/></svg>',
}
NAV = [("dashboard", "Dashboard", "/"), ("pesanan", "Pesanan", "/pesanan"), ("produksi", "Produksi", "/produksi"),
       ("stok", "Stok & QC", "/stok"), ("riwayat", "Riwayat", "/riwayat"), ("sku", "SKU & BOM", "/sku")]


HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def info_samping():
    """Tanggal, jam, shift, dan hal mendesak untuk bagian bawah menu."""
    t = datetime.now()
    rows, _ = plan(session.get("h", 0))
    return {"tanggal": f"{HARI[t.weekday()]}, {t.day} {BULAN[t.month - 1]} {t.year}",
            "jam": t.strftime("%H:%M"),
            "shift": "pagi" if 6 <= t.hour < 14 else "siang" if 14 <= t.hour < 22 else "malam",
            "kirim": sum(1 for r in rows if r["status"] == "open" and r["hari"] <= 2),
            "qc": sum(1 for l in S["lots"] if l["qc"] != "Released")}


@app.context_processor
def ctx():
    return dict(info=info_samping(), view="standar", logo=LOGOS["1"],  # tampilan dan logo tetap
                h=session.get("h", 0), nav=NAV, ep=request.endpoint, SKU=SKU, QC=QC_STATUS)


@app.template_filter("rp")
def rp(n):
    return "Rp " + f"{n:,.0f}".replace(",", ".")


@app.template_filter("tier")
def tier(d):
    return "crit" if d <= 2 else "warn" if d <= 4 else "safe"


def catat(aksi, detail):
    S["log"].insert(0, (datetime.now().strftime("%d/%m %H:%M:%S"), aksi, detail))


# ------------------------------------------------------------------ MESIN OPTIMASI (FEFO)
def plan(h=0):
    """Alokasi stok ke pesanan: First-Expired-First-Out, lewati lot QC terkunci
    dan lot yang sisa umurnya kurang dari syarat minimal pelanggan."""
    t = time.perf_counter()
    sisa = {l["id"]: l["kg"] for l in S["lots"]}
    rows = []
    for o in S["orders"]:
        if o["status"] != "open":
            continue
        butuh = o["kg"]
        for l in sorted((l for l in S["lots"] if l["sku"] == o["sku"] and l["qc"] == "Released"),
                        key=lambda l: l["hari"]):
            d = l["hari"] - h
            if butuh <= 0:
                break
            if d < o["min"] or sisa[l["id"]] <= 0:
                continue
            q = min(butuh, sisa[l["id"]])
            sisa[l["id"]] -= q
            butuh -= q
            rows.append({"key": f'{o["id"]}|{l["id"]}', "oid": o["id"], "lot": l["id"], "sku": o["sku"],
                         "hari": d, "cust": o["cust"], "kg": q, "nilai": q * o["harga"], "status": "open"})
    rows.sort(key=lambda r: r["hari"])
    ms = (time.perf_counter() - t) * 1000
    return rows + S["shipped"], ms


def waktu(ms):
    return "< 0,1 detik" if ms < 100 else f"{ms / 1000:.2f} detik".replace(".", ",")


def metrics(h, rows):
    m = {"crit": 0, "warn": 0, "safe": 0, "var": 0}
    for l in S["lots"]:
        if l["kg"] <= 0:
            continue
        d = l["hari"] - h
        m[tier(d)] += 1
        if d <= 4:
            m["var"] += l["kg"] * SKU[l["sku"]]["harga"]
    risk = [r for r in rows if r["hari"] <= 4]
    m["protected"] = sum(r["nilai"] for r in risk)
    m["saved"] = sum(r["kg"] for r in risk)
    m["locked"] = [l for l in S["lots"] if l["qc"] != "Released"]
    m["urgent"] = [r for r in rows if r["hari"] <= 2 and r["status"] == "open"]
    m["sched"] = [r for r in rows if r["hari"] > 2 or r["status"] == "done"]
    # pesanan yang tidak bisa dipenuhi penuh oleh stok yang ada
    m["kurang"] = []
    for o in S["orders"]:
        if o["status"] != "open":
            continue
        ada = sum(r["kg"] for r in rows if r["oid"] == o["id"] and r["status"] == "open")
        if o["kg"] > ada:
            m["kurang"].append({**o, "kurang": o["kg"] - ada})
    m["dekat"] = sum(1 for l in S["lots"] if l["kg"] > 0 and l["hari"] - h <= 2)
    return m


# ------------------------------------------------------------------ HALAMAN
@app.route("/")
def dashboard():
    h = session.get("h", 0)
    rows, ms = plan(h)
    return render_template("dashboard.html", rows=rows, m=metrics(h, rows), waktu=waktu(ms),
                           wo=S["wo"], lot_total=len(S["lots"]))


@app.route("/set")
def set_pref():
    if "h" in request.args:
        session["h"] = int(request.args["h"])
    return redirect(request.referrer or "/")


@app.route("/stok")
def stok():
    lots = sorted(S["lots"], key=lambda l: l["hari"])  # paling dekat kedaluwarsa di atas
    return render_template("stok.html", lots=lots, h=session.get("h", 0))


@app.post("/stok/qc")
def stok_qc():
    l = next(x for x in S["lots"] if x["id"] == request.form["id"])
    catat("Ubah status QC", f'{l["id"]}: {l["qc"]} → {request.form["qc"]}')
    l["qc"] = request.form["qc"]
    return redirect("/stok")


@app.post("/stok/tambah")
def stok_tambah():
    f = request.form
    n = f"M{len(S['lots']) + 1:02d}"
    S["lots"].append({"id": n, "sku": f["sku"], "kg": float(f["kg"]), "hari": int(f["hari"]), "qc": f["qc"]})
    catat("Tambah lot", f'{n} {SKU[f["sku"]]["nama"]} {f["kg"]} kg')
    return redirect("/stok")


@app.route("/pesanan")
def pesanan():
    return render_template("pesanan.html", orders=S["orders"])


@app.post("/pesanan/tambah")
def pesanan_tambah():
    f = request.form
    # nomor baru = nomor terbesar + 1, supaya tidak dobel setelah ada yang dihapus
    n = f"O-{max([int(o['id'][2:]) for o in S['orders']], default=100) + 1}"
    S["orders"].append({"id": n, "cust": f["cust"], "sku": f["sku"], "kg": float(f["kg"]),
                        "harga": float(f["harga"]), "min": int(f["min"]), "status": "open"})
    catat("Tambah pesanan", f'{n} {f["cust"]} {f["kg"]} kg')
    return redirect("/pesanan")


@app.post("/pesanan/hapus/<oid>")
def pesanan_hapus(oid):
    S["orders"][:] = [o for o in S["orders"] if o["id"] != oid]
    catat("Hapus pesanan", oid)
    return redirect("/pesanan")


@app.route("/sku")
def sku():
    return render_template("sku.html")


@app.post("/sku/tambah")
def sku_tambah():
    f = request.form
    bom = []
    for line in f["bom"].splitlines():  # format: nama,jumlah,satuan
        p = [x.strip() for x in line.split(",")]
        if len(p) == 3:
            bom.append([p[0], float(p[1]), p[2]])
    SKU[f["kode"].upper()] = {"nama": f["nama"], "harga": float(f["harga"]), "umur": int(f["umur"]), "bom": bom}
    catat("Tambah SKU", f'{f["kode"].upper()} {f["nama"]}')
    return redirect("/sku")


@app.route("/produksi")
def produksi():
    rows = []
    for w in S["wo"]:
        keb = [(b[0], b[1] * w["target"], b[2]) for b in SKU[w["sku"]]["bom"]]
        rows.append({**w, "keb": keb})
    return render_template("produksi.html", pilih=request.args.get("sku"), wos=rows, locked=[l for l in S["lots"] if l["qc"] != "Released"])


@app.post("/produksi/update")
def produksi_update():
    w = next(x for x in S["wo"] if x["id"] == request.form["id"])
    w["done"] = max(0, min(w["target"], int(request.form["done"])))
    catat("Update produksi", f'{w["id"]}: {w["done"]}/{w["target"]} unit')
    return redirect("/produksi")


@app.post("/produksi/tambah")
def produksi_tambah():
    f = request.form
    S["wo"].append({"id": f"WO-{len(S['wo']) + 1:02d}", "sku": f["sku"], "line": f["line"],
                    "target": int(f["target"]), "done": 0})
    catat("Tambah Work Order", f'{f["sku"]} {f["target"]} unit di {f["line"]}')
    return redirect("/produksi")


@app.route("/riwayat")
def riwayat():
    return render_template("riwayat.html", log=S["log"])


# ------------------------------------------------------------------ API
@app.post("/api/optimasi")
def api_optimasi():
    rows, ms = plan(session.get("h", 0))
    n = len([r for r in rows if r["status"] == "open"])
    catat("Jalankan optimasi", f"{n} rekomendasi, {waktu(ms)}")
    return jsonify(waktu=waktu(ms), n=n)


@app.post("/api/setujui")
def api_setujui():
    rows, _ = plan(session.get("h", 0))
    r = next((x for x in rows if x["key"] == request.json["key"] and x["status"] == "open"), None)
    if not r:
        return jsonify(ok=False), 404
    lot = next(l for l in S["lots"] if l["id"] == r["lot"])
    o = next(x for x in S["orders"] if x["id"] == r["oid"])
    lot["kg"] -= r["kg"]
    o["kg"] -= r["kg"]
    if o["kg"] <= 0:
        o["status"] = "closed"
    r["status"] = "done"
    S["shipped"].append(r)
    catat("Setujui kirim", f'{r["lot"]} {r["kg"]:.0f} kg → {r["cust"]} ({rp(r["nilai"])})')
    return jsonify(ok=True)


@app.post("/api/ubah")
def api_ubah():
    d = request.json
    o = next((x for x in S["orders"] if x["id"] == d["key"].split("|")[0]), None)
    if not o:
        return jsonify(ok=False), 404
    catat("Ubah pengiriman", f'{o["id"]}: {o["cust"]}, {o["kg"]:.0f} kg → {d["cust"]}, {d["kg"]} kg')
    o["cust"], o["kg"] = d["cust"], float(d["kg"])
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(debug=True)