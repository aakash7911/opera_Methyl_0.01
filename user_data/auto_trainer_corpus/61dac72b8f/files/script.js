(() => {
  const navToggle = document.getElementById("navToggle");
  const navMenu = document.getElementById("navMenu");
  const navLinks = Array.from(document.querySelectorAll(".nav-link"));
  const themeToggle = document.getElementById("themeToggle");
  const themeIcon = document.getElementById("themeIcon");
  const filterButtons = Array.from(document.querySelectorAll(".filter-btn"));
  const projectCards = Array.from(document.querySelectorAll(".project-card"));
  const contactForm = document.getElementById("contactForm");
  const formStatus = document.getElementById("formStatus");
  const yearEl = document.getElementById("year");

  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }

  // Theme initialization (saved preference > system preference)
  const storageKey = "portfolio-theme";
  const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  const savedTheme = localStorage.getItem(storageKey);
  const initialTheme = savedTheme || (prefersDark ? "dark" : "light");

  function applyTheme(theme) {
    if (theme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
      if (themeIcon) themeIcon.textContent = "Dark";
    } else {
      document.documentElement.removeAttribute("data-theme");
      if (themeIcon) themeIcon.textContent = "Light";
    }
    localStorage.setItem(storageKey, theme);
  }

  applyTheme(initialTheme);

  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      applyTheme(isDark ? "light" : "dark");
    });
  }

  // Mobile drawer toggle
  function setMenuOpen(open) {
    if (!navMenu || !navToggle) return;
    navMenu.classList.toggle("is-open", open);
    navToggle.setAttribute("aria-expanded", String(open));
  }

  if (navToggle && navMenu) {
    navToggle.addEventListener("click", () => {
      const isOpen = navMenu.classList.contains("is-open");
      setMenuOpen(!isOpen);
    });

    navLinks.forEach((link) => {
      link.addEventListener("click", () => setMenuOpen(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
      }
    });
  }

  // Project category filter
  if (filterButtons.length && projectCards.length) {
    filterButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const selected = btn.getAttribute("data-filter") || "all";

        filterButtons.forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");

        projectCards.forEach((card) => {
          const category = card.getAttribute("data-category");
          const shouldShow = selected === "all" || category === selected;
          card.classList.toggle("is-hidden", !shouldShow);
        });
      });
    });
  }

  // Active section link highlight on scroll
  const sections = Array.from(document.querySelectorAll("main section[id]"));
  if (sections.length && navLinks.length && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const id = entry.target.getAttribute("id");
          navLinks.forEach((link) => {
            const matches = link.getAttribute("href") === `#${id}`;
            link.classList.toggle("active", matches);
          });
        });
      },
      { rootMargin: "-35% 0px -55% 0px", threshold: 0 }
    );

    sections.forEach((sec) => observer.observe(sec));
  }

  // Contact form validation
  function setFieldError(inputId, errorId, message) {
    const input = document.getElementById(inputId);
    const errorEl = document.getElementById(errorId);
    if (errorEl) errorEl.textContent = message;
    if (input) input.setAttribute("aria-invalid", message ? "true" : "false");
    return !message;
  }

  if (contactForm) {
    contactForm.addEventListener("submit", (event) => {
      event.preventDefault();
      if (formStatus) formStatus.textContent = "";

      const nameVal = (document.getElementById("name")?.value || "").trim();
      const emailVal = (document.getElementById("email")?.value || "").trim();
      const messageVal = (document.getElementById("message")?.value || "").trim();

      const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

      const nameOk = setFieldError(
        "name",
        "nameError",
        nameVal.length < 2 ? "Please enter at least 2 characters." : ""
      );
      const emailOk = setFieldError(
        "email",
        "emailError",
        !emailPattern.test(emailVal) ? "Please enter a valid email address." : ""
      );
      const msgOk = setFieldError(
        "message",
        "messageError",
        messageVal.length < 10 ? "Please write at least 10 characters." : ""
      );

      if (!nameOk || !emailOk || !msgOk) return;

      if (formStatus) {
        formStatus.textContent = "Message validated locally. Connect a form endpoint (like Formspree or an API) to send live emails.";
      }
      contactForm.reset();
    });
  }
})();
