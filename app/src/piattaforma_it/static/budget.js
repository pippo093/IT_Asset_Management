// Nei moduli con data-calcolo-budget: cambiando quantità o costo unitario il budget dell'anno
// si ricalcola (quantità × costo). Si può comunque scrivere un budget diverso: da quel momento,
// finché non si ricarica la pagina, quel budget non viene più toccato.
(function () {
  "use strict";

  function leggi(testo) {
    var t = String(testo).replace(/[\s€]/g, "");
    if (t === "") return null;
    if (/^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(t) || /^-?\d+,\d+$/.test(t)) {
      t = t.replace(/\./g, "").replace(",", ".");
    }
    var n = Number(t);
    return isFinite(n) ? n : null;
  }

  function scrivi(centesimi) {
    var testo = String(centesimi / 100).replace(".", ",");
    return testo;
  }

  document.querySelectorAll("form[data-calcolo-budget]").forEach(function (modulo) {
    var campo = function (nome) { return modulo.elements[nome]; };
    var toccati = {};

    [2026, 2027].forEach(function (anno) {
      var budget = campo("budget_" + anno + "_eur");
      if (budget) budget.addEventListener("input", function () { toccati[anno] = true; });
    });

    function ricalcola(anno) {
      var budget = campo("budget_" + anno + "_eur");
      if (!budget || toccati[anno]) return;
      var quantita = leggi(campo("qta_" + anno).value);
      var costo = leggi(campo("costo_unitario_eur").value);
      if (quantita === null || costo === null || quantita < 0 || costo < 0) return;
      // numeri interi in millesimi e centesimi: niente errori di arrotondamento
      var prodotto = Math.round(quantita * 1000) * Math.round(costo * 100);
      budget.value = scrivi(Math.floor(prodotto / 1000 + 0.5));
    }

    ["qta_2026", "qta_2027", "costo_unitario_eur"].forEach(function (nome) {
      var casella = campo(nome);
      if (!casella) return;
      casella.addEventListener("input", function () {
        [2026, 2027].forEach(ricalcola);
      });
    });
  });
})();
