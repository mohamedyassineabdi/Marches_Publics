/* Fiche procédure : position du jour sur la barre de validité des offres (affichage seulement). */
(function () {
  "use strict";
  document.querySelectorAll("[data-j120]").forEach(function (b) {
    var d = new Date(String(b.getAttribute("data-debut")).slice(0, 10) + "T00:00:00");
    var f = new Date(String(b.getAttribute("data-fin")).slice(0, 10) + "T00:00:00");
    if (isNaN(d) || isNaN(f) || f <= d) return;
    var pct = b.getAttribute("data-signe") === "1" ? 100 : Math.max(2, Math.min(100, (Date.now() - d) / (f - d) * 100));
    var barre = b.querySelector(".j120-barre");
    requestAnimationFrame(function () { barre.style.width = pct.toFixed(1) + "%"; });
  });
})();
