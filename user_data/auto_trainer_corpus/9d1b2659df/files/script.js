const projects = [
  {
    title: "TaskFlow Board",
    category: "web",
    description: "Kanban task tracker jisme drag-and-drop aur local storage support hai."
  },
  {
    title: "PulseUI Kit",
    category: "ui",
    description: "Reusable buttons, modals aur cards ka dark-mode design system."
  },
  {
    title: "Weatherly App",
    category: "web",
    description: "City search aur hourly forecast cards ke saath lightweight weather dashboard."
  }
];

const projectsGrid = document.getElementById("projectsGrid");
const filterBar = document.getElementById("filterBar");
const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");
const contactForm = document.getElementById("contactForm");
const formStatus = document.getElementById("formStatus");
const yearEl = document.getElementById("year");

yearEl.textContent = new Date().getFullYear();

function renderProjects(filter = "all") {
  const filtered =
    filter === "all"
      ? projects
      : projects.filter((project) => project.category === filter);

  projectsGrid.innerHTML = filtered
    .map(
      (project) => `
      <article class="card">
        <h3>${project.title}</h3>
        <p>${project.description}</p>
        <span class="tag">${project.category.toUpperCase()}</span>
      </article>
    `
    )
    .join("");
}

filterBar.addEventListener("click", (event) => {
  const button = event.target.closest(".filter-btn");
  if (!button) return;

  filterBar.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.classList.remove("active");
  });
  button.classList.add("active");

  renderProjects(button.dataset.filter);
});

menuToggle.addEventListener("click", () => {
  navLinks.classList.toggle("open");
});

navLinks.addEventListener("click", (event) => {
  if (event.target.tagName === "A") {
    navLinks.classList.remove("open");
  }
});

contactForm.addEventListener("submit", (event) => {
  event.preventDefault();

  const name = contactForm.name.value.trim();
  const email = contactForm.email.value.trim();
  const message = contactForm.message.value.trim();

  if (!name || !email || !message) {
    formStatus.textContent = "Kripya sabhi fields sahi tarike se bharo.";
    return;
  }

  const validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  if (!validEmail) {
    formStatus.textContent = "Ek valid email address daalo.";
    return;
  }

  formStatus.textContent = `Shukriya ${name}, tumhara message tayyar hai.`;
  contactForm.reset();
});

renderProjects();
