import { env, exit } from "node:process";

try {
  const url = new URL(env.VITE_API_URL || "");
  if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash
    || url.pathname !== "/" || ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)) {
    throw new Error();
  }
} catch {
  console.error("Set VITE_API_URL to the public HTTPS origin of the ECHO API, without credentials, a path, or a query.");
  exit(1);
}
