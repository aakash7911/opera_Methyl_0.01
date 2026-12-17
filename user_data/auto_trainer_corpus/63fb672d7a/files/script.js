const navToggle = document.querySelector(".nav-toggle");
const navMenu = document.querySelector(".nav-menu");
const filterButtons = document.querySelectorAll(".filter-btn");
const projectCards = document.querySelectorAll(".project-card");
const contactForm = document.querySelector("#contact-form");
const formStatus = document.querySelector("#form-status");

// Mobile menu toggle and outside/link closing
if (navToggle && navMenu) {
  navToggle.addEventListener("click", () => {
    const isOpen = navMenu.classList.toggle("is-open");
    navToggle.setAttribute("aria-expanded", String(isOpen));
  });

  navMenu.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navMenu.classList.remove("is-open");
      navToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// Project category filtering
filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const filter = button.dataset.filter;

    filterButtons.forEach((btn) => btn.classList.remove("is-active"));
    button.classList.add("is-active");

    projectCards.forEach((card) => {
      const category = card.dataset.category;
      const matches = filter === "all" || category === filter;
      card.classList.toggle("is-hidden", !matches);
    });
  });
});

// Client-side form validation and feedback
if (contactForm && formStatus) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();

    const formData = new FormData(contactForm);
    const name = String(formData.get("name") || "").trim();
    const email = String(formData.get("email") || "").trim();
    const message = String(formData.get("message") || "").trim();
    const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);

    formStatus.classList.remove("is-ok", "is-err");

    if (!name || !emailValid || !message) {
      formStatus.textContent = "Please enter your name, a valid email address, and a message.";
      formStatus.classList.add("is-err");
      return;
    }

    formStatus.textContent = `Thanks, ${name}. Your message is ready to send.`;
    formStatus.classList.add("is-ok");
    contactForm.reset();
  });
}
