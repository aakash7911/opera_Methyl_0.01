const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");
const filterGroup = document.getElementById("filterGroup");
const projectCards = Array.from(document.querySelectorAll(".project-card"));
const contactForm = document.getElementById("contactForm");
const formStatus = document.getElementById("formStatus");
const yearEl = document.getElementById("year");

// Current year in footer
if (yearEl) {
  yearEl.textContent = String(new Date().getFullYear());
}

// Mobile menu toggle
if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    navLinks.classList.toggle("open");
  });

  navLinks.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navLinks.classList.remove("open");
    });
  });
}

// Project category filtering
if (filterGroup) {
  filterGroup.addEventListener("click", (event) => {
    const button = event.target.closest(".filter-btn");
    if (!button) return;

    const selectedFilter = button.dataset.filter;

    filterGroup.querySelectorAll(".filter-btn").forEach((btn) => {
      btn.classList.toggle("active", btn === button);
    });

    projectCards.forEach((card) => {
      const category = card.dataset.category;
      const shouldShow = selectedFilter === "all" || category === selectedFilter;
      card.classList.toggle("hidden", !shouldShow);
    });
  });
}

// Contact form submission feedback
if (contactForm && formStatus) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();

    const formData = new FormData(contactForm);
    const name = String(formData.get("name") || "").trim();
    const email = String(formData.get("email") || "").trim();
    const message = String(formData.get("message") || "").trim();

    if (!name || !email || !message) {
      formStatus.textContent = "Please fill out all fields before sending.";
      return;
    }

    formStatus.textContent = `Thanks, ${name}. Your message is ready to send.`;
    contactForm.reset();
  });
}
