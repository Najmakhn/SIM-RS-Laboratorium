/* SIMRS Lab — interaksi umum (tanpa framework) */
function toggleSemicircleNav(open) {
  var dock = document.getElementById("dock"); if (!dock) return;
  if (typeof open !== "boolean") open = !dock.classList.contains("is-open");
  var scrim = document.getElementById("dock-scrim"), fan = document.getElementById("nav-popup-open"), btn = document.getElementById("btn-open-nav");
  dock.classList.toggle("is-open", open);
  if (scrim) scrim.classList.toggle("is-open", open);
  if (fan) {
    fan.setAttribute("aria-hidden", String(!open));
    Array.prototype.forEach.call(fan.querySelectorAll("a.dock-item:not(.is-disabled)"), function (a) { a.tabIndex = open ? 0 : -1; });
  }
  if (btn) { btn.setAttribute("aria-expanded", String(open)); btn.setAttribute("aria-label", open ? "Tutup menu navigasi" : "Buka menu navigasi"); }
}
document.addEventListener("keydown", function (e) { if (e.key === "Escape") toggleSemicircleNav(false); });

(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // konfirmasi sebelum submit
  $$("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!confirm(f.dataset.confirm)) e.preventDefault(); });
  });

  // barcode Code128 & QR
  if (window.JsBarcode) $$("svg.barcode").forEach(function (s) {
    JsBarcode(s, s.dataset.code, { format: "CODE128", height: 44, width: 1.6, displayValue: false, margin: 0 });
  });
  if (window.qrcode) $$("[data-qr]").forEach(function (el) {
    var q = qrcode(0, "M"); q.addData(el.dataset.qr); q.make();
    el.innerHTML = q.createSvgTag({ cellSize: 3, margin: 0, scalable: true });
    var svg = el.querySelector("svg"); if (svg) { svg.setAttribute("width", "100%"); svg.setAttribute("height", "100%"); }
  });

  // pemanggilan antrian bersuara (Web Speech API)
  var sp = $("[data-speak]");
  if (sp && "speechSynthesis" in window) {
    var u = new SpeechSynthesisUtterance(sp.dataset.speak); u.lang = "id-ID"; u.rate = 0.9;
    speechSynthesis.cancel(); speechSynthesis.speak(u);
  }
  // waktu tunggu berjalan
  var wt = $("#wait-timer");
  if (wt) {
    var since = new Date(wt.dataset.since.replace(" ", "T") + ":00");
    var tick = function () {
      var s = Math.max(0, Math.floor((Date.now() - since.getTime()) / 1000));
      wt.textContent = ("0" + Math.floor(s / 60)).slice(-2) + " menit " + ("0" + (s % 60)).slice(-2) + " detik";
    };
    tick(); setInterval(tick, 1000);
  }

  // ---- Form order baru -----------------------------------------------------
  var form = $("#order-form");
  if (form) {
    var inp = $("#pasien-q"), box = $("#pasien-ac"), hid = $("#patient_id"), rm = $("#no-rm"), pj = $("#pasien-pj"), tm;
    var boxes = $$('input[name="test_id"]', form);
    var rp = function (n) { return "Rp " + Math.round(n).toLocaleString("id-ID"); };
    function recalc() {
      var key = (pj.dataset.pj || "Umum").toLowerCase(), total = 0, n = 0, tubes = {};
      boxes.forEach(function (c) {
        var price = +c.dataset[key];
        c.closest("label").querySelector("[data-harga]").textContent = rp(price);
        if (c.checked) { total += price; n++; tubes[c.dataset.tabung] = 1; }
      });
      $("#sum-pj").textContent = pj.dataset.pj || "—";
      $("#sum-n").textContent = n + " Pemeriksaan";
      $("#sum-tabung").textContent = Object.keys(tubes).length ? Object.keys(tubes).map(function (k) { return "1x " + k; }).join(", ") : "—";
      $("#sum-total").textContent = rp(total);
    }
    boxes.forEach(function (c) { c.addEventListener("change", recalc); });
    $$("[data-paket]").forEach(function (b) {
      b.addEventListener("click", function () {
        var ids = JSON.parse(b.dataset.paket).map(String);
        boxes.forEach(function (c) { if (ids.indexOf(c.value) > -1) c.checked = true; });
        recalc();
      });
    });
    inp.addEventListener("input", function () {
      clearTimeout(tm); hid.value = ""; rm.value = "";
      if (!inp.value.trim()) { box.hidden = true; return; }
      tm = setTimeout(function () {
        fetch("/api/patients?q=" + encodeURIComponent(inp.value)).then(function (r) { return r.json(); }).then(function (rows) {
          box.innerHTML = "";
          if (!rows.length) box.innerHTML = '<div class="p-3 font-body text-body-sm text-light-on-surface-variant">Pasien tidak ditemukan. <a class="text-light-primary underline" href="/patients/baru">Daftarkan pasien baru</a></div>';
          rows.forEach(function (p) {
            var b = document.createElement("button"); b.type = "button";
            b.className = "block w-full text-left px-4 py-2.5 hover:bg-light-secondary-container font-body text-body-md";
            b.innerHTML = "<b></b> <span class='text-light-on-surface-variant text-body-sm'></span>";
            b.firstChild.textContent = p.nama;
            b.lastChild.textContent = p.no_rm + " • " + p.penjamin + " • " + (p.jenis_kelamin === "L" ? "L" : "P") + ", " + p.umur + " th";
            b.onclick = function () { hid.value = p.id; inp.value = p.nama; rm.value = p.no_rm; pj.dataset.pj = p.penjamin; pj.textContent = p.penjamin; box.hidden = true; recalc(); };
            box.appendChild(b);
          });
          box.hidden = false;
        });
      }, 180);
    });
    document.addEventListener("click", function (e) { if (!box.contains(e.target) && e.target !== inp) box.hidden = true; });
    recalc();
  }
})();

function toggleTheme() {
  var root = document.documentElement, dark = !root.classList.contains("dark");
  root.classList.toggle("dark", dark);
  try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (e) {}
}
document.addEventListener("click", function (e) {
  Array.prototype.forEach.call(document.querySelectorAll("details.profile[open]"), function (d) { if (!d.contains(e.target)) d.removeAttribute("open"); });
});
document.addEventListener("keydown", function (e) {
  if (e.key === "Escape") Array.prototype.forEach.call(document.querySelectorAll("details.profile[open]"), function (d) { d.removeAttribute("open"); });
});
