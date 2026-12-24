const navToggle = document.getElementById("navToggle");
const navMenu = document.getElementById("navMenu");
const contactForm = document.getElementById("contactForm");
const formStatus = document.getElementById("formStatus");
const yearEl = document.getElementById("year");

if (yearEl) {
  yearEl.textContent = new Date().getFullYear();
}

// Mobile menu toggle
if (navToggle && navMenu) {
  navToggle.addEventListener("click", () => {
    const isOpen = navMenu.classList.toggle("open");
    navToggle.setAttribute("aria-expanded", String(isOpen));
  });

  // Close menu when a nav link is clicked
  navMenu.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navMenu.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// Form validation and submission handling
function setError(id, msg) {
  const el = document.getElementById(id);
  if (el) el.textContent = msg;
}

if (contactForm) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();
    formStatus.textContent = "";

    const nameInput = document.getElementById("name");
    const emailInput = document.getElementById("email");
    const messageInput = document.getElementById("message");

    const name = nameInput.value.trim();
    const email = emailInput.value.trim();
    const message = messageInput.value.trim();

    let isValid = true;

    if (name.length < 2) {
      setError("nameError", "Please enter at least 2 characters.");
      isValid = false;
    } else {
      setError("nameError", "");
    }

    const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (!emailPattern.test(email)) {
      setError("emailError", "Please enter a valid email address.");
      isValid = false;
    } else {
      setError("emailError", "");
    }

    if (message.length < 10) {
      setError("messageError", "Message should be at least 10 characters.");
      isValid = false;
    } else {
      setError("messageError", "");
    }

    if (!isValid) return;

    formStatus.textContent = "Thanks! Your message has been validated and is ready to send.";
    contactForm.reset();
  });
}
