(() => {
  const menus = document.querySelectorAll(".profile-menu, .mobile-menu");
  const navLinks = document.querySelectorAll(".nav-link[data-nav-key]");
  const placeholderPath = window.location.pathname === "/" && window.location.hash === "#/";

  if (placeholderPath) {
    const selectedKey = sessionStorage.getItem("fifariends:active-nav");
    navLinks.forEach((link) => {
      const isActive = link.dataset.navKey === selectedKey;
      link.classList.toggle("active", isActive);
      if (isActive) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    });
  } else {
    sessionStorage.removeItem("fifariends:active-nav");
  }

  navLinks.forEach((link) => {
    if (link.getAttribute("href") === "/#/") {
      link.addEventListener("click", () => {
        sessionStorage.setItem("fifariends:active-nav", link.dataset.navKey);
      });
    }
  });

  document.addEventListener("click", (event) => {
    menus.forEach((menu) => {
      if (menu.open && !menu.contains(event.target)) {
        menu.open = false;
      }
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
      return;
    }

    menus.forEach((menu) => {
      if (menu.open) {
        menu.open = false;
        menu.querySelector("summary")?.focus();
      }
    });
  });
})();
