const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");
const filterButtons = document.querySelectorAll(".filter-btn");
const projectCards = document.querySelectorAll(".project-card");
const contactForm = document.getElementById("contactForm");
const formStatus = document.getElementById("formStatus");
const yearSpan = document.getElementById("year");

if (yearSpan) {
  yearSpan.textContent = new Date().getFullYear();
}

// Mobile menu toggle
if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });

  navLinks.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navLinks.classList.remove("open");
      menuToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// Project category filtering
filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const selectedCategory = button.dataset.filter;

    filterButtons.forEach((btn) => btn.classList.remove("active"));
    button.classList.add("active");

    projectCards.forEach((card) => {
      const cardCategory = card.dataset.category;
      const shouldShow = selectedCategory === "all" || cardCategory === selectedCategory;
      card.style.display = shouldShow ? "" : "none";
    });
  });
});

// Contact form validation & feedback
if (contactForm && formStatus) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();

    const name = contactForm.name.value.trim();
    const email = contactForm.email.value.trim();
    const message = contactForm.message.value.trim();
    const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

    formStatus.classList.remove("success", "error");

    if (!name || !email || !message) {
      formStatus.textContent = "Kripya sabhi fields fill karein.";
      formStatus.classList.add("error");
      return;
    }

    if (!emailPattern.test(email)) {
      formStatus.textContent = "Ek valid email address enter karein.";
      formStatus.classList.add("error");
      return;
    }

    formStatus.textContent = `Shukriya, ${name}! Aapka message tayyar hai—backend endpoint connect karke isse live send kar sakte hain.`;
    formStatus.classList.add("success");
    contactForm.reset();
  });
}
