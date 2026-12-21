/* En commun. — interactions légères (aucune dépendance) */
(function () {
  "use strict";

  // Fermeture manuelle des messages flash.
  document.addEventListener("click", function (evenement) {
    var bouton = evenement.target.closest("[data-fermer-alerte]");
    if (!bouton) {
      return;
    }
    var alerte = bouton.closest(".alerte");
    if (alerte) {
      alerte.remove();
    }
  });

  // Demande de confirmation avant les actions sensibles (suppression, confirmation…).
  document.addEventListener("submit", function (evenement) {
    var formulaire = evenement.target;
    var message = formulaire.getAttribute && formulaire.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      evenement.preventDefault();
    }
  });

  // Copie du lien d'invitation dans le presse-papiers.
  document.addEventListener("click", function (evenement) {
    var bouton = evenement.target.closest("[data-copier]");
    if (!bouton) {
      return;
    }
    var champ = document.querySelector(bouton.getAttribute("data-copier"));
    if (!champ) {
      return;
    }

    var texteInitial = bouton.textContent;
    var signalerCopie = function () {
      bouton.textContent = bouton.getAttribute("data-copie-ok") || "Copié !";
      window.setTimeout(function () {
        bouton.textContent = texteInitial;
      }, 2200);
    };

    var copierAvecAPI = function () {
      if (navigator.clipboard && window.isSecureContext) {
        return navigator.clipboard.writeText(champ.value).then(signalerCopie);
      }
      return Promise.reject(new Error("API presse-papiers indisponible"));
    };

    copierAvecAPI().catch(function () {
      // Solution de repli (notamment en HTTP sur une adresse réseau local).
      champ.focus();
      champ.select();
      try {
        if (document.execCommand("copy")) {
          signalerCopie();
        }
      } catch (erreur) {
        window.prompt("Copiez le lien manuellement :", champ.value);
      }
    });
  });
})();
