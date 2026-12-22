const form = document.getElementById("regForm");
const message = document.getElementById("message");

form.addEventListener("submit", function (event) {
  event.preventDefault();

  const name = document.getElementById("name").value.trim();
  const email = document.getElementById("email").value.trim();
  const branch = document.getElementById("branch").value;

  if (!name || !email || !branch) {
    message.style.color = "#dc2626";
    message.textContent = "Please fill out all fields before submitting.";
    return;
  }

  message.style.color = "#16a34a";
  message.textContent = `Registered ${name} (${branch}) successfully!`;
  form.reset();
});
