const menuToggle = document.getElementById("menu-toggle");
const navMenu = document.getElementById("nav-menu");
const filterButtons = document.querySelectorAll(".filter-btn");
const projectCards = document.querySelectorAll(".project-card");
const contactForm = document.getElementById("contact-form");
const formStatus = document.getElementById("form-status");
const yearEl = document.getElementById("year");

// Current year in footer
if (yearEl) {
  yearEl.textContent = String(new Date().getFullYear());
}

// Mobile navigation toggle
if (menuToggle && navMenu) {
  menuToggle.addEventListener("click", () => {
    const isOpen = navMenu.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });

  navMenu.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navMenu.classList.remove("open");
      menuToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// Project category filtering
filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const selected = button.dataset.filter || "all";

    filterButtons.forEach((btn) => btn.classList.remove("active"));
    button.classList.add("active");

    projectCards.forEach((card) => {
      const category = card.dataset.category;
      const matches = selected === "all" || category === selected;
      card.classList.toggle("hidden", !matches);
    });
  });
});

// Contact form validation and feedback
if (contactForm && formStatus) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();

    const name = contactForm.name.value.trim();
    const email = contactForm.email.value.trim();
    const message = contactForm.message.value.trim();
    const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

    formStatus.className = "form-status";

    if (!name || !email || !message) {
      formStatus.textContent = "Kripya sabhi required fields bhar dein.";
      formStatus.classList.add("error");
      return;
    }

    if (!emailPattern.test(email)) {
      formStatus.textContent = "Ek valid email address enter karein.";
      formStatus.classList.add("error");
      return;
    }

    formStatus.textContent = "Shukriya " + name + "! Aapka message successfully send ho gaya hai.";
    formStatus.classList.add("success");
    contactForm.reset();
  });
}
