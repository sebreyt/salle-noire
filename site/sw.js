/* Service worker du site public des paillasses d'optique : un seul worker pour tout le
   domaine, accueil et trois instruments (chacun sous son propre manifest, donc sa propre
   icône installée, mais tous à la racine du site).

   Règles :
     - /api/ et toute requête non GET ne passent JAMAIS par ici : hors ligne, le compteur
       anonyme échoue en silence, comme sans réseau ;
     - une page (navigation) est demandée au réseau d'abord — c'est elle qui porte les
       adresses versionnées du nouveau code, et elle est no-cache côté serveur — le cache
       ne sert qu'en repli hors ligne ;
     - une adresse versionnée ?v=<empreinte> vient du cache : son contenu ne change jamais ;
     - le reste (figures, images, polices) est mis en cache à l'usage, réseau d'abord.

   La liste précachée et la version du cache sont écrites par le build, jamais à la main :
   le fichier servi est régénéré à chaque publication. */
"use strict";

var CACHE = "optique-57e6cc2eb8";
var PRECACHE = [
  "/",
  "/index.html",
  "/michelson/",
  "/michelson/index.html",
  "/goniometre/",
  "/goniometre/index.html",
  "/banc-optique/",
  "/banc-optique/index.html",
  "/manifest.webmanifest",
  "/michelson/manifest.webmanifest",
  "/goniometre/manifest.webmanifest",
  "/banc-optique/manifest.webmanifest",
  "/favicon.svg",
  "/favicon-32.png",
  "/apple-touch-icon.png",
  "/apple-touch-icon-michelson.png",
  "/apple-touch-icon-goniometre.png",
  "/apple-touch-icon-banc.png",
  "/icone-192.png",
  "/icone-512.png",
  "/icone-maskable-512.png",
  "/icone-michelson-192.png",
  "/icone-michelson-512.png",
  "/icone-michelson-maskable-512.png",
  "/icone-goniometre-192.png",
  "/icone-goniometre-512.png",
  "/icone-goniometre-maskable-512.png",
  "/icone-banc-192.png",
  "/icone-banc-512.png",
  "/icone-banc-maskable-512.png",
  "/commun/app-michelson-coeur.js?v=6eda1ebdfe",
  "/commun/app-paillasse.js?v=e907ec9bb3",
  "/commun/app-paillasse-michelson.js?v=11b5036858",
  "/commun/app-goniometre-coeur.js?v=b4b10ea6dd",
  "/commun/app-paillasse-goniometre.js?v=51314a2cda",
  "/commun/app-banc-coeur.js?v=a3beb5bebb",
  "/commun/app-paillasse-banc.js?v=2a7512c9a8",
  "/commun/paillasse.css?v=9f427e79ee",
  "/commun/compteur.js?v=0d325213a9",
  "/commun/retour.js?v=3b0bddb461",
  "/commun/pwa.js?v=7ff072eab3",
];

self.addEventListener("install", function (e) {
  self.skipWaiting();
  e.waitUntil(
    caches.open(CACHE).then(function (c) {
      // addAll échouerait en bloc pour une seule adresse manquante : on tolère l'absence.
      return Promise.all(PRECACHE.map(function (u) {
        return c.add(u).catch(function () {});
      }));
    })
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches.keys().then(function (noms) {
      return Promise.all(noms.map(function (n) {
        return n === CACHE ? null : caches.delete(n);
      }));
    }).then(purgerVersionsPerimees)
      .then(function () { return self.clients.claim(); })
  );
});

/* Une seule version par fichier dans le cache : le nom du cache suit la liste précachée,
   mais les pages mises en cache à l'usage (documentation) survivent d'une publication à
   l'autre et peuvent réclamer l'ancienne adresse d'un fichier versionné. On ne garde que
   la version que réclame la liste courante. */
function purgerVersionsPerimees() {
  var voulu = {};
  PRECACHE.forEach(function (u) {
    var i = u.indexOf("?v=");
    if (i > 0) voulu[u.slice(0, i)] = u.slice(i + 3);
  });
  return caches.open(CACHE).then(function (c) {
    return c.keys().then(function (reqs) {
      return Promise.all(reqs.map(function (r) {
        var u = new URL(r.url);
        var v = u.searchParams.get("v");
        if (!v) return null;
        var attendu = voulu[u.pathname];
        return attendu && attendu !== v ? c.delete(r) : null;
      }));
    });
  }).catch(function () {});
}

function garder(req, rep) {
  if (!rep || rep.status !== 200 || rep.type !== "basic") return;
  var copie = rep.clone();
  caches.open(CACHE).then(function (c) { c.put(req, copie); });
}

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;

  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.indexOf("/api/") === 0) return;

  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req).then(function (rep) {
        garder(req, rep);
        return rep;
      }).catch(function () {
        // Hors ligne. La requête peut porter une chaîne de requête (campagne, ?utm) que
        // l'adresse précachée n'a pas : on retombe sur le chemin, puis sur l'accueil.
        return caches.match(req).then(function (r) {
          return r || caches.match(url.pathname);
        }).then(function (r) {
          return r || caches.match("/");
        });
      })
    );
    return;
  }

  // Adresse versionnée : cache d'abord, elle ne change jamais de contenu.
  if (url.searchParams.has("v")) {
    e.respondWith(
      caches.match(req).then(function (r) {
        return r || fetch(req).then(function (rep) {
          garder(req, rep);
          return rep;
        });
      })
    );
    return;
  }

  // Le reste : réseau d'abord, cache en repli (et non un cache-first qui figerait une
  // figure retouchée).
  e.respondWith(
    fetch(req).then(function (rep) {
      garder(req, rep);
      return rep;
    }).catch(function () { return caches.match(req); })
  );
});
