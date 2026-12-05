/* Input hasil: flag otomatis, rumus turunan, delta check, tarik hasil alat */
(function () {
  "use strict";
  var $ = function (s) { return document.querySelector(s); };
  var $$ = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  var CHIP = "px-2.5 py-0.5 rounded-full font-label text-label-sm ";
  var UI = {
    N: ["Normal", "bg-success-container text-on-success-container"], H: ["H (High)", "bg-warning-container text-on-warning-container"],
    L: ["L (Low)", "bg-warning-container text-on-warning-container"], A: ["Abnormal", "bg-warning-container text-on-warning-container"],
    HH: ["KRITIS (Panic)", "bg-critical text-on-critical"], LL: ["KRITIS (Panic)", "bg-critical text-on-critical"]
  };
  var num = function (v) { return parseFloat(String(v).replace(",", ".")); };
  var opt = function (v) { return v === "" || v === undefined ? null : +v; };

  function flagOf(el) {
    var v = num(el.value);
    if (el.value.trim() === "" || isNaN(v)) return null;
    var lo = opt(el.dataset.lo), hi = opt(el.dataset.hi), kl = opt(el.dataset.kmin), kh = opt(el.dataset.kmax);
    if (kl !== null && v < kl) return "LL";
    if (kh !== null && v > kh) return "HH";
    if (lo !== null && v < lo) return "L";
    if (hi !== null && v > hi) return "H";
    return "N";
  }
  function paint(el, flag) {
    var pid = el.dataset.pid, cell = $("#flag_" + pid), row = $("#row_" + pid), delta = $("#delta_" + pid);
    if (!cell) return;
    cell.innerHTML = flag ? '<span class="' + CHIP + UI[flag][1] + '">' + UI[flag][0] + "</span>" : "";
    var crit = flag === "HH" || flag === "LL";
    if (row) row.classList.toggle("bg-critical-container/25", crit);
    el.classList.toggle("border-critical", crit); el.classList.toggle("text-critical", crit);
    if (delta && el.dataset.prev) {
      var c = num(el.value), p = num(el.dataset.prev);
      delta.textContent = !isNaN(c) && p ? el.dataset.prev + " (" + ((c - p) / p * 100 >= 0 ? "+" : "") + ((c - p) / p * 100).toFixed(1) + "%)" : el.dataset.prev;
      delta.classList.toggle("text-critical", crit);
    }
  }
  function derive(test) {
    $$('input[data-rumus][data-test="' + test + '"]').forEach(function (d) {
      if (!d.dataset.rumus) return;
      var expr = d.dataset.rumus, ok = /^[A-Z0-9_+\-*\/(). ]+$/.test(expr);
      $$('input[data-test="' + test + '"][data-code]').forEach(function (s) {
        if (s === d) return;
        var v = num(s.value); expr = expr.replace(new RegExp("\\b" + s.dataset.code + "\\b", "g"), isNaN(v) ? "NaN" : v);
      });
      var out = "";
      try { if (ok && expr.indexOf("NaN") < 0) { var r = Function('"use strict";return (' + expr + ")")(); if (isFinite(r)) out = r.toFixed(+d.dataset.dec); } } catch (e) {}
      d.value = out; paint(d, flagOf(d));
    });
  }
  $$("input[data-pid]").forEach(function (el) {
    if (el.type === "hidden") return;
    if (!el.dataset.rumus) el.addEventListener("input", function () {
      paint(el, flagOf(el)); derive(el.dataset.test);
      var h = $("#alat_" + el.dataset.pid); if (h) h.value = "";
    });
  });
  $$("select[data-pid]").forEach(function (el) {
    var upd = function () {
      var cell = $("#flag_" + el.dataset.pid);
      cell.innerHTML = el.value ? '<span class="' + CHIP + UI[el.value === el.dataset.normal ? "N" : "A"][1] + '">' + UI[el.value === el.dataset.normal ? "N" : "A"][0] + "</span>" : "";
    };
    el.addEventListener("change", upd);
  });

  var btn = $("#btn-alat");
  if (btn) btn.addEventListener("click", function () {
    btn.disabled = true;
    fetch(btn.dataset.url).then(function (r) { return r.json(); }).then(function (data) {
      var tests = {};
      Object.keys(data).forEach(function (pid) {
        var el = document.getElementById("val_" + pid); if (!el) return;
        el.value = data[pid];
        if (el.tagName === "INPUT") { paint(el, flagOf(el)); tests[el.dataset.test] = 1; } else el.dispatchEvent(new Event("change"));
        var h = document.getElementById("alat_" + pid); if (h) h.value = "1";
      });
      Object.keys(tests).forEach(derive);
    }).finally(function () { btn.disabled = false; });
  });
})();
