/* Клиентско търсене по заглавия (search-index.json) */
(function () {
  "use strict";
  var box = document.getElementById("search-results");
  if (!box) return;
  var lang = box.getAttribute("data-lang") || "bg";
  var prefix = box.getAttribute("data-prefix") || "";
  var msgNo = box.getAttribute("data-noresults") || "Няма резултати";
  var msgCount = box.getAttribute("data-results") || "резултата";

  function norm(s) { return (s || "").toLowerCase(); }

  function run(index, q) {
    var terms = norm(q).split(/\s+/).filter(Boolean);
    if (!terms.length) { box.innerHTML = ""; return; }
    var res = index.filter(function (e) {
      if (e.l !== lang && !(lang === "en" && e.l === "bg")) return false;
      var t = norm(e.t) + " " + norm(e.s);
      return terms.every(function (w) { return t.indexOf(w) !== -1; });
    }).slice(0, 100);
    if (!res.length) {
      box.innerHTML = '<p class="sr-count">' + msgNo + "</p>";
      return;
    }
    var html = '<p class="sr-count">' + res.length + " " + msgCount + "</p>";
    res.forEach(function (e) {
      var href = prefix + e.u;
      html += '<div class="sr-item"><a href="' + href.replace(/"/g, "&quot;") + '">'
        + e.t.replace(/</g, "&lt;") + "</a>"
        + (e.s ? '<span class="sr-section">' + e.s.replace(/</g, "&lt;") + "</span>" : "")
        + "</div>";
    });
    box.innerHTML = html;
  }

  var q = new URLSearchParams(location.search).get("q") || "";
  var input = document.getElementById("sq");
  if (input) input.value = q;

  fetch(prefix + "search-index.json")
    .then(function (r) { return r.json(); })
    .then(function (index) {
      run(index, q);
      if (input) {
        input.addEventListener("input", function () {
          run(index, input.value);
        });
      }
    })
    .catch(function () {
      box.innerHTML = '<p class="sr-count">Индексът не може да бъде зареден.</p>';
    });
})();
