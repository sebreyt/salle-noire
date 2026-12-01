/* Enregistrement du service worker du site public des paillasses (voir /sw.js) : une fois
   visité, le site s'ouvre et fonctionne hors ligne ; installé sur un téléphone, il occupe
   tout l'écran.

   Chargé par toutes les pages servies. Rien à faire en file:// (pages ouvertes depuis le
   disque, export hors ligne) : aucun service worker ne s'y enregistre, et l'appel
   laisserait une erreur dans la console. */
(function () {
  if (!("serviceWorker" in navigator)) return;
  var hote = location.hostname;
  if (location.protocol !== "https:" && hote !== "localhost" && hote !== "127.0.0.1") return;
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  });
})();
