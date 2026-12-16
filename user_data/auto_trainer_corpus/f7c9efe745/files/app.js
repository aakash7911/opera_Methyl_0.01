const argon2 = require("argon2");
const crypto = require("crypto");

async function hashPassword(plainPassword) {
  return argon2.hash(plainPassword, {
    type: argon2.argon2id,
    memoryCost: 65536, // 64 MB
    timeCost: 3,
    parallelism: 1,
  });
}

async function verifyPassword(storedHash, candidatePassword) {
  return argon2.verify(storedHash, candidatePassword);
}

// Dummy hash used so login timing stays consistent even if user is not found
const DUMMY_HASH_PROMISE = hashPassword(crypto.randomBytes(32).toString("hex"));

async function login(storedHashOrNull, candidatePassword) {
  const targetHash = storedHashOrNull || (await DUMMY_HASH_PROMISE);
  const isValid = await verifyPassword(targetHash, candidatePassword);
  return Boolean(storedHashOrNull && isValid);
}

(async () => {
  const hash = await hashPassword("MyStrongPass#2026");
  console.log("Stored hash:", hash);
  console.log("Valid login:", await login(hash, "MyStrongPass#2026"));
  console.log("Wrong password:", await login(hash, "WrongPass123"));
  console.log("Unknown user:", await login(null, "MyStrongPass#2026"));
})();
