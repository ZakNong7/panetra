const toast = (t) => { const e = document.getElementById('toast'); e.textContent = t; e.classList.add('show'); setTimeout(() => e.classList.remove('show'), 2600); };
const post = (u, d) => fetch(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d || {}) }).then(r => r.json());
async function setujui(key) { const r = await post('/api/setujui', { key }); if (r.ok) { toast('Pengiriman disetujui'); setTimeout(() => location.reload(), 500); } }
async function ubah(key, kg, cust) {
  const c = prompt('Tujuan pengiriman:', cust); if (c === null) return;
  const q = prompt('Jumlah (kg):', kg); if (q === null || isNaN(q) || q <= 0) return;
  const r = await post('/api/ubah', { key, kg: q, cust: c }); if (r.ok) { toast('Pengiriman diubah'); setTimeout(() => location.reload(), 500); }
}
// tombol "Ubah": data diambil dari atribut, aman untuk nama berisi tanda kutip
document.addEventListener('click', e => { const b = e.target.closest('[data-ubah]'); if (b) ubah(b.dataset.ubah, b.dataset.kg, b.dataset.cust); });

document.querySelectorAll('table').forEach(t => {
  const heads = [...t.querySelectorAll('thead th')], body = t.tBodies[0];
  // judul kolom untuk tampilan kartu di HP
  [...body.rows].forEach(r => [...r.cells].forEach((c, i) => { if (!c.colSpan || c.colSpan === 1) c.dataset.label = heads[i]?.textContent.trim() || ''; }));
});

// pencarian + filter
document.querySelectorAll('.tools').forEach(box => {
  const t = box.parentElement.querySelector('table');
  const saring = () => {
    const kata = [...box.querySelectorAll('input,select')].map(x => x.value.toLowerCase());
    [...t.tBodies[0].rows].forEach(r => {
      const teks = [...r.cells].map(c => c.querySelector('select')?.value ?? c.textContent).join(' ').toLowerCase();
      r.hidden = !kata.every(k => teks.includes(k));
    });
  };
  box.addEventListener('input', saring);
});

// klik judul kolom untuk mengurutkan
document.querySelectorAll('th[data-urut]').forEach(th => th.addEventListener('click', () => {
  const body = th.closest('table').tBodies[0], i = th.cellIndex, arah = th.dataset.arah === '1' ? -1 : 1;
  th.dataset.arah = arah;
  const nilai = r => r.cells[i]?.dataset.v ?? r.cells[i]?.textContent.trim() ?? '';
  [...body.rows].sort((a, b) => arah * nilai(a).localeCompare(nilai(b), 'id', { numeric: true })).forEach(r => body.appendChild(r));
}));

async function optimasi() {
  const r = await post('/api/optimasi');
  document.querySelectorAll('.waktu').forEach(e => e.textContent = r.waktu);
  toast(`Optimasi selesai: ${r.n} rekomendasi dalam ${r.waktu}`);
}

// kartu "kurang stok" berwarna hijau kalau semua pesanan terpenuhi
document.querySelectorAll('.todo .card:first-child:not(.bad)').forEach(c => c.classList.add('aman'));

// angka menghitung naik saat halaman dibuka
if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
  document.querySelectorAll('.big:not(.waktu), .heronum b, .strip b:not(.waktu)').forEach(el => {
    const asli = el.textContent, cocok = asli.match(/\d[\d.]*/);
    if (!cocok || /,|\.\d{1,2}(?!\d)/.test(asli)) return;
    const target = Number(cocok[0].replace(/\./g, '')), mulai = performance.now();
    const gerak = t => {
      const p = Math.max(0, Math.min(1, (t - mulai) / 900));
      el.textContent = p < 1 ? asli.replace(cocok[0], Math.round(target * (1 - (1 - p) ** 3)).toLocaleString('id-ID')) : asli;
      if (p < 1) requestAnimationFrame(gerak);
    };
    requestAnimationFrame(gerak);
  });
}