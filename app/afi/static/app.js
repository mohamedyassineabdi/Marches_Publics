/* Agent marchés publics AFI : comportements d'interface (aucune donnée envoyée). */
(function () {
  "use strict";
  var corps = document.body;
  var bouton = document.querySelector("[data-menu]");
  var lateral = document.getElementById("lateral");

  function menu(ouvert) {
    corps.classList.toggle("menu-ouvert", ouvert);
    if (bouton) bouton.setAttribute("aria-expanded", ouvert ? "true" : "false");
    if (ouvert && lateral) {
      var cible = lateral.querySelector("a.actif") || lateral.querySelector("a");
      if (cible) cible.focus({ preventScroll: true });
    }
  }
  if (bouton) bouton.addEventListener("click", function () { menu(!corps.classList.contains("menu-ouvert")); });
  document.querySelectorAll("[data-fermer-menu]").forEach(function (el) {
    el.addEventListener("click", function () { menu(false); });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && corps.classList.contains("menu-ouvert")) { menu(false); if (bouton) bouton.focus(); }
  });

  /* Thème : clair, sombre ou automatique ; mémorisé dans un cookie (lu par le serveur, sans flash au chargement) */
  var choixTheme = document.querySelector("[data-choix-theme]");
  if (choixTheme) {
    choixTheme.addEventListener("click", function (e) {
      var b = e.target.closest("[data-theme-valeur]");
      if (!b) return;
      var v = b.getAttribute("data-theme-valeur");
      var racine = document.documentElement;
      racine.classList.add("transition-theme");
      racine.setAttribute("data-theme", v);
      var meta = document.querySelector('meta[name="color-scheme"]');
      if (meta) meta.setAttribute("content", v === "clair" ? "light" : v === "sombre" ? "dark" : "light dark");
      document.cookie = "theme=" + v + "; path=/; max-age=31536000; SameSite=Lax";
      choixTheme.querySelectorAll("[data-theme-valeur]").forEach(function (x) {
        x.setAttribute("aria-pressed", x === b ? "true" : "false");
      });
      setTimeout(function () { racine.classList.remove("transition-theme"); }, 320);
    });
  }

  /* Raccourci clavier : « / » place le curseur dans la recherche */
  var rech = document.querySelector(".recherche-globale input");
  if (rech) {
    document.addEventListener("keydown", function (e) {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
      var t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      e.preventDefault();
      rech.focus();
    });
  }

  /* La page active reste visible dans la barre latérale */
  if (lateral) {
    var actif = lateral.querySelector("a.actif");
    if (actif && actif.offsetTop > lateral.clientHeight - 80) {
      lateral.scrollTop = actif.offsetTop - lateral.clientHeight / 2;
    }
  }

  /* Filet sous la barre haute seulement quand le contenu passe dessous */
  var haut = document.querySelector(".haut");
  if (haut) {
    var maj = function () { haut.classList.toggle("defile", window.scrollY > 4); };
    window.addEventListener("scroll", maj, { passive: true });
    maj();
  }

  /* Retour immédiat à l'envoi d'un formulaire long (évite les doubles envois) */
  document.querySelectorAll("form[method=post]:not([data-chat-form])").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      var b = e.submitter;
      if (b && b.tagName === "BUTTON" && !b.classList.contains("petit")) {
        setTimeout(function () { b.disabled = true; }, 0);
        setTimeout(function () { b.disabled = false; }, 8000); /* téléchargement : la page reste */
      }
    });
  });
  /* Groupes de la barre latérale : repli mémorisé (le groupe de la page active reste ouvert) */
  document.querySelectorAll("details.nav-groupe").forEach(function (g) {
    var cle = "nav-" + g.getAttribute("data-groupe");
    try {
      var v = localStorage.getItem(cle);
      if (g.querySelector("a.actif")) g.open = true;
      else if (v !== null) g.open = v === "1";
    } catch (e) { /* stockage indisponible */ }
    g.querySelector("summary").addEventListener("click", function () {
      setTimeout(function () { try { localStorage.setItem(cle, g.open ? "1" : "0"); } catch (e) { /* idem */ } }, 0);
    });
  });

  /* Cloche de notification : fermeture au clic extérieur et à Échap */
  var cloche = document.querySelector("[data-cloche]");
  if (cloche) {
    document.addEventListener("click", function (e) {
      if (cloche.open && !cloche.contains(e.target)) cloche.open = false;
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && cloche.open) { cloche.open = false; cloche.querySelector("summary").focus(); }
    });
  }

  /* Messages de confirmation : fermeture */
  document.querySelectorAll("[data-fermer-message]").forEach(function (b) {
    b.addEventListener("click", function () { b.closest(".message").remove(); });
  });

  /* Listes : toute la ligne ouvre la fiche (le lien reste la cible au clavier) */
  document.querySelectorAll("table.cliquable").forEach(function (t) {
    t.addEventListener("click", function (e) {
      if (e.target.closest("a, button, input, select, summary, form") || String(window.getSelection())) return;
      var l = e.target.closest("tr");
      var a = l && l.querySelector("a[href]");
      if (a) window.location.href = a.href;
    });
  });

  /* Onglets d'une fiche : section visible mise en évidence */
  var onglets = document.querySelector(".onglets:not(.onglets-statiques)");
  if (onglets) {
    var liens = Array.prototype.slice.call(onglets.querySelectorAll("a"));
    var suivre = function () {
      var courant = null;
      liens.forEach(function (a) {
        var s = document.getElementById(a.getAttribute("href").slice(1));
        if (s && s.getBoundingClientRect().top < 160) courant = a;
      });
      liens.forEach(function (a) { a.classList.toggle("actif", a === courant); });
    };
    window.addEventListener("scroll", suivre, { passive: true });
    suivre();
  }

  window.addEventListener("pageshow", function (e) {
    if (e.persisted) document.querySelectorAll("button:disabled").forEach(function (b) { b.disabled = false; });
  });
})();
