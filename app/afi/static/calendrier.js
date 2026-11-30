/* Vue calendrier (mois) construite à partir des échéances, séances et jours fériés déjà affichés dans la page.
   Affichage seulement : aucune donnée n'est envoyée ni modifiée. */
(function () {
  "use strict";
  var racine = document.documentElement, ar = racine.dir === "rtl", langue = racine.lang || "fr";
  var T = ar ? { auj: "اليوم", prec: "الشهر السابق", suiv: "الشهر التالي", rien: "لا شيء في هذا اليوم.", ech: "آجال", sea: "جلسات", fer: "عطل", plus: "أخرى" }
             : { auj: "Aujourd'hui", prec: "Mois précédent", suiv: "Mois suivant", rien: "Rien ce jour-là.", ech: "Échéances", sea: "Séances", fer: "Jours fériés", plus: "de plus" };
  function iso(d) { return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2); }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function ton(ev) {
    if (ev.type === "ferie") return "ferie";
    if (ev.type === "seance") return "seance";
    var e = (ev.etat || "").toLowerCase();
    if (e.indexOf("escalade") >= 0 || e.indexOf("depass") >= 0) return "danger";
    if (e.indexOf("aujourd") >= 0 || e.indexOf("imminente") >= 0) return "attention";
    if (e.indexOf("respect") >= 0) return "ok";
    return "echeance";
  }

  document.querySelectorAll("[data-calendrier]").forEach(function (boite) {
    var evs = [];
    boite.querySelectorAll(".cal-donnees li").forEach(function (li) {
      var d = (li.getAttribute("data-date") || "").slice(0, 10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(d)) return;
      evs.push({ date: d, type: li.getAttribute("data-type"), etat: li.getAttribute("data-etat"), lien: li.getAttribute("data-lien"),
                 heure: li.getAttribute("data-heure"), texte: li.textContent.trim() });
    });
    var parJour = {};
    evs.forEach(function (e) { (parJour[e.date] = parJour[e.date] || []).push(e); });
    var aujourdhui = iso(new Date()), vue = new Date(), choisi = aujourdhui;
    vue.setDate(1);

    var tete = el("div", "cal-tete");
    var titre = el("h2", "cal-titre");
    var nav = el("div", "cal-nav");
    var bPrec = el("button", "cal-fleche", ar ? "›" : "‹"); bPrec.type = "button"; bPrec.setAttribute("aria-label", T.prec);
    var bAuj = el("button", "cal-auj", T.auj); bAuj.type = "button";
    var bSuiv = el("button", "cal-fleche", ar ? "‹" : "›"); bSuiv.type = "button"; bSuiv.setAttribute("aria-label", T.suiv);
    nav.append(bPrec, bAuj, bSuiv);
    var legende = el("div", "cal-legende");
    [["danger", ar ? "متجاوز" : "Dépassée"], ["attention", ar ? "قريب" : "Imminente"], ["echeance", T.ech], ["seance", T.sea], ["ferie", T.fer]].forEach(function (l) {
      if (!evs.some(function (e) { return ton(e) === l[0]; })) return;
      var s = el("span", "cal-leg"); s.append(el("i", "ton-cal-" + l[0]), document.createTextNode(l[1])); legende.append(s);
    });
    tete.append(titre, legende, nav);
    var corps = el("div", "cal-corps");
    var grille = el("div", "cal-grille");
    var panneau = el("aside", "cal-panneau");
    panneau.setAttribute("aria-live", "polite");
    corps.append(grille, panneau);
    boite.append(tete, corps);

    var fmtMois = new Intl.DateTimeFormat(langue, { month: "long", year: "numeric" });
    var fmtJour = new Intl.DateTimeFormat(langue, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    var fmtCourt = new Intl.DateTimeFormat(langue, { weekday: "short" });

    function detail() {
      panneau.textContent = "";
      var d = new Date(choisi + "T00:00:00");
      panneau.append(el("p", "cal-panneau-date", fmtJour.format(d)));
      var liste = parJour[choisi] || [];
      if (!liste.length) { panneau.append(el("p", "doux", T.rien)); return; }
      var ul = el("ul", "cal-liste");
      liste.forEach(function (e) {
        var li = el("li", "cal-item ton-cal-" + ton(e));
        var corpsItem = e.lien ? el("a") : el("span");
        if (e.lien) corpsItem.href = e.lien;
        if (e.heure) corpsItem.append(el("b", "cal-heure", e.heure + " "));
        corpsItem.append(document.createTextNode(e.texte));
        corpsItem.dir = "auto";
        li.append(corpsItem);
        ul.append(li);
      });
      panneau.append(ul);
    }

    function rendre() {
      var t = fmtMois.format(vue);
      titre.textContent = t.charAt(0).toUpperCase() + t.slice(1);
      grille.textContent = "";
      var lundi = new Date(2024, 0, 1); // un lundi
      for (var k = 0; k < 7; k++) {
        var j = new Date(lundi); j.setDate(lundi.getDate() + k);
        grille.append(el("div", "cal-jsem" + (k >= 5 ? " we" : ""), fmtCourt.format(j).replace(".", "")));
      }
      var debut = new Date(vue), decalage = (debut.getDay() + 6) % 7;
      debut.setDate(1 - decalage);
      for (var i = 0; i < 42; i++) {
        var jour = new Date(debut); jour.setDate(debut.getDate() + i);
        if (i >= 35 && jour.getMonth() !== vue.getMonth()) break;
        var cle = iso(jour), liste = parJour[cle] || [];
        var c = el("button", "cal-jour");
        c.type = "button";
        c.setAttribute("data-date", cle);
        if (jour.getMonth() !== vue.getMonth()) c.classList.add("hors");
        if (cle === aujourdhui) c.classList.add("auj");
        if (cle === choisi) c.classList.add("choisi");
        if (((jour.getDay() + 6) % 7) >= 5) c.classList.add("we");
        if (liste.some(function (e) { return e.type === "ferie"; })) c.classList.add("ferie");
        c.setAttribute("aria-label", fmtJour.format(jour) + (liste.length ? " : " + liste.length : ""));
        c.append(el("span", "cal-num", String(jour.getDate())));
        var puces = el("span", "cal-puces");
        liste.slice(0, 3).forEach(function (e) {
          var p = el("span", "cal-puce ton-cal-" + ton(e), (e.heure ? e.heure + " " : "") + e.texte);
          p.dir = "auto";
          puces.append(p);
        });
        if (liste.length > 3) puces.append(el("span", "cal-plus", "+" + (liste.length - 3) + " " + T.plus));
        c.append(puces);
        grille.append(c);
      }
      detail();
    }
    grille.addEventListener("click", function (e) {
      var c = e.target.closest(".cal-jour");
      if (!c) return;
      choisi = c.getAttribute("data-date");
      grille.querySelectorAll(".choisi").forEach(function (x) { x.classList.remove("choisi"); });
      c.classList.add("choisi");
      detail();
    });
    bPrec.addEventListener("click", function () { vue.setMonth(vue.getMonth() - 1); rendre(); });
    bSuiv.addEventListener("click", function () { vue.setMonth(vue.getMonth() + 1); rendre(); });
    bAuj.addEventListener("click", function () { vue = new Date(); vue.setDate(1); choisi = aujourdhui; rendre(); });
    rendre();
  });
})();
