/* Община Благоевград — навигация и филтри (без външни зависимости) */
(function () {
  "use strict";

  // Мобилно меню
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.getElementById("mainnav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // Падащи менюта (клавиатурно достъпни)
  var items = document.querySelectorAll(".nav-item");
  items.forEach(function (li) {
    var btn = li.querySelector("button.nav-top");
    if (!btn) return;
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var wasOpen = li.classList.contains("open");
      items.forEach(function (o) {
        o.classList.remove("open");
        var b = o.querySelector("button.nav-top");
        if (b) b.setAttribute("aria-expanded", "false");
      });
      if (!wasOpen) {
        li.classList.add("open");
        btn.setAttribute("aria-expanded", "true");
      }
    });
  });
  document.addEventListener("click", function () {
    items.forEach(function (o) {
      o.classList.remove("open");
      var b = o.querySelector("button.nav-top");
      if (b) b.setAttribute("aria-expanded", "false");
    });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      items.forEach(function (o) { o.classList.remove("open"); });
    }
  });

  // Филтър по заглавие за дълги списъци и таблици
  document.querySelectorAll(".list-filter").forEach(function (inp) {
    var target = document.getElementById(inp.getAttribute("data-target"));
    if (!target) return;
    var rows = target.tagName === "TABLE"
      ? Array.prototype.slice.call(target.querySelectorAll("tbody tr"))
      : Array.prototype.slice.call(target.children);
    inp.addEventListener("input", function () {
      var q = inp.value.trim().toLowerCase();
      rows.forEach(function (r) {
        r.style.display = !q || r.textContent.toLowerCase().indexOf(q) !== -1 ? "" : "none";
      });
    });
  });

  // Филтър за телефонния указател (скрива редове и празни звена)
  var regFilter = document.querySelector(".registry-filter");
  var registry = document.getElementById("registry");
  if (regFilter && registry) {
    var units = registry.querySelectorAll(".registry-unit");
    regFilter.addEventListener("input", function () {
      var q = regFilter.value.trim().toLowerCase();
      units.forEach(function (u) {
        var unitText = (u.querySelector("h2,h3,h4") || {}).textContent || "";
        var unitMatch = unitText.toLowerCase().indexOf(q) !== -1;
        var any = false;
        u.querySelectorAll("tbody tr").forEach(function (tr) {
          var show = !q || unitMatch || tr.textContent.toLowerCase().indexOf(q) !== -1;
          tr.style.display = show ? "" : "none";
          if (show) any = true;
        });
        u.style.display = (!q || any || unitMatch) ? "" : "none";
      });
    });
  }

  // Отваряне на елемент от котва (#c12345)
  if (location.hash) {
    var el = document.querySelector(location.hash);
    if (el && el.tagName === "DETAILS") { el.open = true; }
  }
})();
