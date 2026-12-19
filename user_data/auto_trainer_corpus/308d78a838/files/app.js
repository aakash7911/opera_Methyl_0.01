const filterButtons = document.querySelectorAll(".filter-btn");
const projectCards = document.querySelectorAll(".project-card");
const contactForm = document.getElementById("contactForm");
const formStatus = document.getElementById("formStatus");

filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const selectedCategory = button.dataset.filter;

    filterButtons.forEach((btn) => btn.classList.remove("active"));
    button.classList.add("active");

    projectCards.forEach((card) => {
      const cardCategory = card.dataset.category;
      const shouldShow = selectedCategory === "all" || cardCategory === selectedCategory;
      card.style.display = shouldShow ? "flex" : "none";
    });
  });
});

contactForm.addEventListener("submit", (event) => {
  event.preventDefault();

  const name = document.getElementById("name").value.trim();
  const email = document.getElementById("email").value.trim();
  const message = document.getElementById("message").value.trim();
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  formStatus.className = "form-status";

  if (name.length < 2) {
    formStatus.textContent = "অনুগ্রহ করে কমপক্ষে ২ অক্ষরের একটি সঠিক নাম লিখুন।";
    formStatus.classList.add("error");
    return;
  }

  if (!emailRegex.test(email)) {
    formStatus.textContent = "অনুগ্রহ করে একটি বৈধ ইমেইল ঠিকানা দিন।";
    formStatus.classList.add("error");
    return;
  }

  if (message.length < 10) {
    formStatus.textContent = "অনুগ্রহ করে কমপক্ষে ১০ অক্ষরের একটি বার্তা লিখুন।";
    formStatus.classList.add("error");
    return;
  }

  formStatus.textContent = `ধন্যবাদ, ${name}! আপনার বার্তাটি সফলভাবে যাচাই করা হয়েছে।`;
  formStatus.classList.add("success");
  contactForm.reset();
});
