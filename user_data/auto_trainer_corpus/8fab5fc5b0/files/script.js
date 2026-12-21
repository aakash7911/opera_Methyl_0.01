(function () {
  const root = document.documentElement;
  const themeToggle = document.getElementById("theme-toggle");
  const themeIcon = document.getElementById("theme-icon");
  const menuToggle = document.getElementById("menu-toggle");
  const primaryNav = document.getElementById("primary-nav");
  const navLinks = Array.from(document.querySelectorAll(".nav-link"));
  const sections = Array.from(document.querySelectorAll("main section[id]"));
  const filterButtons = Array.from(document.querySelectorAll(".filter-btn"));
  const projectCards = Array.from(document.querySelectorAll(".project-card"));
  const contactForm = document.getElementById("contact-form");
  const formStatus = document.getElementById("form-status");
  const yearEl = document.getElementById("year");

  // Dynamic footer year
  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }

  // Theme management (saved in localStorage)
  function applyTheme(theme) {
    root.setAttribute("data-theme", theme);
    if (themeIcon) {
      themeIcon.textContent = theme === "dark" ? "☀️" : "🌙";
    }
    try {
      localStorage.setItem("portfolio-theme", theme);
    } catch (_) {
      // Ignore storage restriction errors
    }
  }

  const savedTheme = (() => {
    try {
      return localStorage.getItem("portfolio-theme");
    } catch (_) {
      return null;
    }
  })();

  if (savedTheme === "light" || savedTheme === "dark") {
    applyTheme(savedTheme);
  } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
    applyTheme("light");
  } else {
    applyTheme("dark");
  }

  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const current = root.getAttribute("data-theme") === "light" ? "light" : "dark";
      applyTheme(current === "light" ? "dark" : "light");
    });
  }

  // Mobile drawer toggle
  function setMenuState(isOpen) {
    if (!menuToggle || !primaryNav) return;
    menuToggle.setAttribute("aria-expanded", String(isOpen));
    primaryNav.classList.toggle("is-open", isOpen);
  }

  if (menuToggle && primaryNav) {
    menuToggle.addEventListener("click", () => {
      const isExpanded = menuToggle.getAttribute("aria-expanded") === "true";
      setMenuState(!isExpanded);
    });

    navLinks.forEach((link) => {
      link.addEventListener("click", () => setMenuState(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        setMenuState(false);
      }
    });
  }

  // Active section highlight on scroll
  function updateActiveNav() {
    const scrollPos = window.scrollY + 140;
    let currentId = "";

    sections.forEach((section) => {
      const top = section.offsetTop;
      const height = section.offsetHeight;
      if (scrollPos >= top && scrollPos < top + height) {
        currentId = section.getAttribute("id") || "";
      }
    });

    navLinks.forEach((link) => {
      const href = link.getAttribute("href") || "";
      const isMatch = currentId && href === `#${currentId}`;
      link.classList.toggle("active", Boolean(isMatch));
    });
  }

  window.addEventListener("scroll", updateActiveNav, { passive: true });
  updateActiveNav();

  // Project category filtering
  filterButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const category = btn.getAttribute("data-filter") || "all";

      filterButtons.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");

      projectCards.forEach((card) => {
        const cardCategory = card.getAttribute("data-category");
        const shouldShow = category === "all" || cardCategory === category;
        card.classList.toggle("is-hidden", !shouldShow);
      });
    });
  });

  // Contact form validation & submission feedback
  function setFieldError(inputId, errorId, message) {
    const input = document.getElementById(inputId);
    const errorEl = document.getElementById(errorId);
    if (errorEl) errorEl.textContent = message;
    if (input) input.setAttribute("aria-invalid", message ? "true" : "false");
  }

  if (contactForm) {
    contactForm.addEventListener("submit", (event) => {
      event.preventDefault();

      const nameInput = document.getElementById("name");
      const emailInput = document.getElementById("email");
      const messageInput = document.getElementById("message");

      const nameVal = nameInput ? nameInput.value.trim() : "";
      const emailVal = emailInput ? emailInput.value.trim() : "";
      const messageVal = messageInput ? messageInput.value.trim() : "";

      let isValid = true;

      if (nameVal.length < 2) {
        setFieldError("name", "name-error", "Kam se kam 2 characters ka naam likhein.");
        isValid = false;
      } else {
        setFieldError("name", "name-error", "");
      }

      const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
      if (!emailPattern.test(emailVal)) {
        setFieldError("email", "email-error", "Sahi email address enter karein.");
        isValid = false;
      } else {
        setFieldError("email", "email-error", "");
      }

      if (messageVal.length < 10) {
        setFieldError("message", "message-error", "Message kam se kam 10 characters ka hona chahiye.");
        isValid = false;
      } else {
        setFieldError("message", "message-error", "");
      }

      if (!isValid) {
        if (formStatus) {
          formStatus.textContent = "Please highlighted fields ko check karein.";
          formStatus.className = "form-status error";
        }
        return;
      }

      if (formStatus) {
        formStatus.textContent = "Shukriya! Aapka message tayar ho gaya hai.";
        formStatus.className = "form-status success";
      }
      contactForm.reset();
    });
  }
})();
