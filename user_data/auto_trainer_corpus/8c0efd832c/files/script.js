const navToggle = document.querySelector(".nav-toggle");
const navMenu = document.querySelector(".nav-menu");
const navLinks = document.querySelectorAll(".nav-link");
const themeToggle = document.getElementById("theme-toggle");
const contactForm = document.getElementById("contact-form");
const formStatus = document.getElementById("form-status");
const sections = document.querySelectorAll("main section[id]");

// Mobile menu toggle
if (navToggle && navMenu) {
  navToggle.addEventListener("click", () => {
    const isOpen = navMenu.classList.toggle("open");
    navToggle.setAttribute("aria-expanded", String(isOpen));
  });

  navLinks.forEach((link) => {
    link.addEventListener("click", () => {
      navMenu.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// Theme switcher with localStorage persistence
function applyTheme(isDark) {
  document.body.classList.toggle("dark-theme", isDark);
  if (themeToggle) {
    themeToggle.textContent = isDark ? "Light Mode" : "Dark Mode";
  }
}

const savedTheme = localStorage.getItem("portfolio-theme");
if (savedTheme === "dark") {
  applyTheme(true);
} else if (!savedTheme && window.matchMedia("(prefers-color-scheme: dark)").matches) {
  applyTheme(true);
}

if (themeToggle) {
  themeToggle.addEventListener("click", () => {
    const nextDark = !document.body.classList.contains("dark-theme");
    applyTheme(nextDark);
    localStorage.setItem("portfolio-theme", nextDark ? "dark" : "light");
  });
}

// Highlight active navigation section on scroll
function updateActiveLink() {
  const scrollPos = window.scrollY + 140;
  sections.forEach((section) => {
    const top = section.offsetTop;
    const height = section.offsetHeight;
    const id = section.getAttribute("id");
    const matchingLink = document.querySelector(`.nav-link[href="#${id}"]`);

    if (matchingLink && scrollPos >= top && scrollPos < top + height) {
      navLinks.forEach((l) => l.classList.remove("active"));
      matchingLink.classList.add("active");
    }
  });
}

window.addEventListener("scroll", updateActiveLink, { passive: true });
updateActiveLink();

// Contact form validation and feedback
function setFieldError(fieldName, message) {
  const errorEl = document.querySelector(`.error-msg[data-for="${fieldName}"]`);
  if (errorEl) {
    errorEl.textContent = message;
  }
}

function isValidEmail(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}

if (contactForm) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();
    formStatus.textContent = "";

    const nameInput = document.getElementById("name");
    const emailInput = document.getElementById("email");
    const messageInput = document.getElementById("message");

    const nameVal = nameInput.value.trim();
    const emailVal = emailInput.value.trim();
    const messageVal = messageInput.value.trim();

    let isValid = true;

    if (!nameVal) {
      setFieldError("name", "Please enter your name.");
      isValid = false;
    } else {
      setFieldError("name", "");
    }

    if (!emailVal || !isValidEmail(emailVal)) {
      setFieldError("email", "Please enter a valid email address.");
      isValid = false;
    } else {
      setFieldError("email", "");
    }

    if (messageVal.length < 10) {
      setFieldError("message", "Message kam se kam 10 characters ka hona chahiye.");
      isValid = false;
    } else {
      setFieldError("message", "");
    }

    if (!isValid) {
      return;
    }

    formStatus.textContent = "Shukriya! Aapka message validate ho gaya hai.";
    contactForm.reset();
  });
}
