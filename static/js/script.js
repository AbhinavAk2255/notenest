/*
 * NoteNest - small vanilla JavaScript helpers.
 * 1. Light / dark theme toggle
 * 2. Mobile sidebar
 * 3. Character counters for the note form
 * 4. Auto-hide toast messages
 */

(function () {
  "use strict";

  /* ---------------------------------------------------------- 1. theme */

  var THEME_KEY = "notenest-theme";

  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function toggleTheme() {
    var next = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (error) {
      /* private browsing: the theme simply resets next time */
    }
  }

  var themeButtons = document.querySelectorAll("#theme-toggle, [data-theme-button]");
  for (var i = 0; i < themeButtons.length; i++) {
    themeButtons[i].addEventListener("click", toggleTheme);
  }

  /* ---------------------------------------------------------- 2. menu */

  var sidebar = document.getElementById("sidebar");
  var backdrop = document.querySelector(".sidebar-backdrop");

  function openMenu() {
    if (!sidebar) return;
    sidebar.classList.add("is-open");
    if (backdrop) backdrop.classList.add("is-visible");
  }

  function closeMenu() {
    if (!sidebar) return;
    sidebar.classList.remove("is-open");
    if (backdrop) backdrop.classList.remove("is-visible");
  }

  var openButton = document.querySelector("[data-menu-open]");
  if (openButton) openButton.addEventListener("click", openMenu);

  var closeButtons = document.querySelectorAll("[data-menu-close]");
  for (var j = 0; j < closeButtons.length; j++) {
    closeButtons[j].addEventListener("click", closeMenu);
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeMenu();
  });

  // Close the drawer after tapping a navigation link.
  if (sidebar) {
    sidebar.addEventListener("click", function (event) {
      if (event.target.closest("a")) closeMenu();
    });
  }

  /* ---------------------------------------------------------- 3. counters */

  var counters = document.querySelectorAll("[data-counter-for]");
  for (var k = 0; k < counters.length; k++) {
    (function (counter) {
      var field = document.getElementById(counter.getAttribute("data-counter-for"));
      var max = parseInt(counter.getAttribute("data-max"), 10) || 0;

      function update() {
        var length = field ? field.value.length : 0;
        counter.textContent = length + "/" + max;
        counter.classList.toggle("is-near-limit", max > 0 && length > max * 0.9);
      }

      if (field) {
        field.addEventListener("input", update);
        update();
      }
    })(counters[k]);
  }

  /* ---------------------------------------------------------- 4. toasts */

  function dismiss(toast) {
    if (toast && toast.parentNode) toast.parentNode.removeChild(toast);
  }

  var closeToastButtons = document.querySelectorAll("[data-toast-close]");
  for (var m = 0; m < closeToastButtons.length; m++) {
    closeToastButtons[m].addEventListener("click", function () {
      dismiss(this.closest(".toast"));
    });
  }

  var toasts = document.querySelectorAll(".toast");
  for (var n = 0; n < toasts.length; n++) {
    (function (toast) {
      window.setTimeout(function () {
        dismiss(toast);
      }, 4000);
    })(toasts[n]);
  }
})();
