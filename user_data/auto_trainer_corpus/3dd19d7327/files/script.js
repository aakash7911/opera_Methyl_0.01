const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");
const navItems = navLinks ? Array.from(navLinks.querySelectorAll("a")) : [];
const sections = Array.from(document.querySelectorAll("main section[id]"));
const contactForm = document.getElementById("contactForm");
const formStatus = document.getElementById("formStatus");

// Mobile navigation drawer toggle
if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });

  // Close menu when a link is clicked on mobile
  navItems.forEach((link) => {
    link.addEventListener("click", () => {
      navLinks.classList.remove("open");
      menuToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// Highlight active navigation link while scrolling
function updateActiveNav() {
  const scrollPosition = window.scrollY + 120;

  sections.forEach((section) => {
    const top = section.offsetTop;
    const height = section.offsetHeight;
    const id = section.getAttribute("id");

    if (scrollPosition >= top && scrollPosition < top + height) {
      navItems.forEach((link) => {
        link.classList.toggle("active", link.getAttribute("href") === `#${id}`);
      });
    }
  });
}

window.addEventListener("scroll", updateActiveNav, { passive: true });
updateActiveNav();

// Contact form validation and feedback
if (contactForm && formStatus) {
  contactForm.addEventListener("submit", (event) => {
    event.preventDefault();

    const name = contactForm.name.value.trim();
    const email = contactForm.email.value.trim();
    const message = contactForm.message.value.trim();
    const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

    if (!name || !email || !message) {
      formStatus.textContent = "Please sabhi fields fill karein.";
      formStatus.style.color = "#fca5a5";
      return;
    }

    if (!emailPattern.test(email)) {
      formStatus.textContent = "Please ek valid email address daalein.";
      formStatus.style.color = "#fca5a5";
      return;
    }

    formStatus.textContent = `Shukriya ${name}, aapka message ready hai. Backend endpoint connect karke ise live send kar sakte hain.`;
    formStatus.style.color = "#86efac";
    contactForm.reset();
  });
}
