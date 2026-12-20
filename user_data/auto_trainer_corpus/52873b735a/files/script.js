// Mobile Navigation Toggle
const navToggle = document.getElementById("navToggle");
const navMenu = document.getElementById("navMenu");
const navLinks = document.querySelectorAll(".nav-link");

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

// Active Section Highlight on Scroll
const sections = document.querySelectorAll("main section[id]");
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
  { rootMargin: "-40% 0px -50% 0px" }
);

sections.forEach((sec) => observer.observe(sec));

// Project Category Filtering
const filterButtons = document.querySelectorAll(".filter-btn");
const projectCards = document.querySelectorAll(".project-card");

filterButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    const filter = btn.dataset.filter;

    filterButtons.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");

    projectCards.forEach((card) => {
      const category = card.dataset.category;
      const shouldShow = filter === "all" || category === filter;
      card.classList.toggle("hidden", !shouldShow);
    });
  });
});

// Project Details Modal
const projectDetails = {
  taskflow: {
    category: "Web Application",
    title: "TaskFlow Workspace",
    description:
      "Designed for fast daily task management without bloated menus. Tasks persist in localStorage and can be filtered by priority or status.",
    highlights: [
      "Zero-dependency vanilla JavaScript state store",
      "Responsive board layout adaptable from mobile to widescreen",
      "Keyboard-friendly controls and clear focus states"
    ]
  },
  pulsedocs: {
    category: "UI & Design System",
    title: "PulseDocs Design Kit",
    description:
      "A clean documentation starter focused on typographic rhythm, consistent spacing tokens, and accessible contrast ratios.",
    highlights: [
      "CSS custom properties for spacing, type scale, and surfaces",
      "Sticky navigation and mobile drawer pattern",
      "Readable measure and line-height for technical guides"
    ]
  },
  metricpulse: {
    category: "Web Application",
    title: "MetricPulse Monitor",
    description:
      "Displays service health, response times, and recent incidents in a scannable layout built for rapid triage.",
    highlights: [
      "Modular card grid with clear status hierarchy",
      "Client-side filtering and incident inspection",
      "Optimized layout shifts for steady rendering"
    ]
  }
};

const modal = document.getElementById("projectModal");
const modalBackdrop = document.getElementById("modalBackdrop");
const modalClose = document.getElementById("modalClose");
const modalCategory = document.getElementById("modalCategory");
const modalTitle = document.getElementById("modalTitle");
const modalDescription = document.getElementById("modalDescription");
const modalHighlights = document.getElementById("modalHighlights");

function openProjectModal(projectKey) {
  const data = projectDetails[projectKey];
  if (!data || !modal) return;

  modalCategory.textContent = data.category;
  modalTitle.textContent = data.title;
  modalDescription.textContent = data.description;
  modalHighlights.innerHTML = data.highlights
    .map((item) => `<li>${item}</li>`)
    .join("");

  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  modalClose?.focus();
}

function closeProjectModal() {
  if (!modal) return;
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
}

document.querySelectorAll(".project-link").forEach((button) => {
  button.addEventListener("click", () => {
    openProjectModal(button.dataset.project);
  });
});

modalClose?.addEventListener("click", closeProjectModal);
modalBackdrop?.addEventListener("click", closeProjectModal);

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && modal?.classList.contains("open")) {
    closeProjectModal();
  }
});

// Contact Form Validation & Submission Feedback
const contactForm = document.getElementById("contactForm");
const nameInput = document.getElementById("name");
const emailInput = document.getElementById("email");
const messageInput = document.getElementById("message");
const nameError = document.getElementById("nameError");
const emailError = document.getElementById("emailError");
const messageError = document.getElementById("messageError");
const formStatus = document.getElementById("formStatus");

function validateEmail(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}

contactForm?.addEventListener("submit", (event) => {
  event.preventDefault();

  nameError.textContent = "";
  emailError.textContent = "";
  messageError.textContent = "";
  formStatus.textContent = "";

  let isValid = true;

  if (!nameInput.value.trim() || nameInput.value.trim().length < 2) {
    nameError.textContent = "Please enter at least 2 characters for your name.";
    isValid = false;
  }

  if (!validateEmail(emailInput.value)) {
    emailError.textContent = "Please enter a valid email address.";
    isValid = false;
  }

  if (!messageInput.value.trim() || messageInput.value.trim().length < 10) {
    messageError.textContent = "Please enter a message of at least 10 characters.";
    isValid = false;
  }

  if (!isValid) return;

  formStatus.textContent = "Message validated and ready to send. Connect your backend or form endpoint to receive submissions.";
  contactForm.reset();
});

// Dynamic Copyright Year
const yearEl = document.getElementById("year");
if (yearEl) {
  yearEl.textContent = String(new Date().getFullYear());
}
