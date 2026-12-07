/* Pratinjau langsung: isian editor -> lembar laporan (elemen #pv-<nama>). */
(function () {
  "use strict";
  document.querySelectorAll("[data-bind]").forEach(function (el) {
    el.addEventListener("input", function () {
      var k = el.getAttribute("data-bind"), v = el.value.trim() || "-";
      var t = document.getElementById("pv-" + k);
      if (t) t.textContent = v;
      if (k === "dpjp") { var s = document.getElementById("pv-dpjp_ttd"); if (s) s.textContent = v; }
      if (k === "tgl_hasil") { var d = document.getElementById("pv-tgl_hasil_ttd"); if (d) d.textContent = v; }
      var row = document.getElementById("row-" + k);
      if (row) row.classList.toggle("hidden", v === "-");
    });
  });
})();
