const form = document.getElementById("signupForm");
const nameInput = document.getElementById("nameInput");
const message = document.getElementById("message");

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = nameInput.value.trim();

  if (!value) {
    message.textContent = "Please enter your name before submitting.";
    return;
  }

  message.textContent = `Welcome, ${value}!`;
});
