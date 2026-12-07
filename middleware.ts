/**
 * Vercel Routing Middleware: the access gate for the whole deployment.
 *
 * It runs before every request (pages, static files and /api functions) and
 * refuses anything that does not carry a valid signed device cookie.
 *
 *   GET /pair?token=<PAIRING_TOKEN>   sets the cookie and redirects to /
 *   /api/cron/tick, /api/health       also accept `Authorization: Bearer <CRON_SECRET>`
 *   /robots.txt and the app icons     public (they reveal nothing but a name)
 *
 * Cookie value: `v1.<issued-at unix seconds>.<base64url HMAC-SHA256>`, the MAC
 * being over `v1.<issued-at>` keyed with DEVICE_COOKIE_SECRET. Rotating that
 * secret revokes every device. backend/app/core/device_auth.py repeats the same
 * check inside FastAPI; keep the two in step.
 *
 * Framework-agnostic form: a default export taking a Web `Request`, using only
 * Web Crypto, with `next()` from `@vercel/functions` to continue the request.
 */
import { next } from "@vercel/functions";

export const COOKIE_NAME = "__Host-woodcote-device";
export const COOKIE_VERSION = "v1";
/** 400 days: the longest lifetime browsers honour for a cookie. */
export const COOKIE_MAX_AGE = 400 * 24 * 60 * 60;
const CLOCK_SKEW = 5 * 60;

const CRON_PATHS = new Set(["/api/cron/tick", "/api/health"]);
const PUBLIC_PATHS = new Set([
  "/robots.txt",
  // Fetched by the browser without credentials when installing to a home screen.
  "/manifest.json",
  "/homeos-app-icon.png",
  "/homeos-app-icon.svg",
  "/favicon.ico",
]);

const ROBOTS = "noindex, nofollow";

export interface GateEnv {
  DEVICE_COOKIE_SECRET?: string;
  PAIRING_TOKEN?: string;
  CRON_SECRET?: string;
}

const encoder = new TextEncoder();

function base64url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromBase64url(text: string): Uint8Array | null {
  if (!/^[A-Za-z0-9_-]+$/.test(text)) return null;
  try {
    const binary = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(binary, (char) => char.charCodeAt(0));
  } catch {
    return null;
  }
}

function hmacKey(secret: string, usages: KeyUsage[]): Promise<CryptoKey> {
  return crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    usages,
  );
}

export async function signDeviceCookie(secret: string, issuedAt?: number): Promise<string> {
  const issued = issuedAt ?? Math.floor(Date.now() / 1000);
  const payload = `${COOKIE_VERSION}.${issued}`;
  const mac = await crypto.subtle.sign("HMAC", await hmacKey(secret, ["sign"]), encoder.encode(payload));
  return `${payload}.${base64url(new Uint8Array(mac))}`;
}

export async function verifyDeviceCookie(
  secret: string | undefined,
  value: string | null | undefined,
  now?: number,
): Promise<boolean> {
  if (!secret || !value) return false;
  const parts = value.split(".");
  if (parts.length !== 3 || parts[0] !== COOKIE_VERSION || !/^\d{1,12}$/.test(parts[1])) return false;
  const mac = fromBase64url(parts[2]);
  if (!mac) return false;
  // subtle.verify compares in constant time.
  const valid = await crypto.subtle.verify(
    "HMAC",
    await hmacKey(secret, ["verify"]),
    mac,
    encoder.encode(`${parts[0]}.${parts[1]}`),
  );
  if (!valid) return false;
  const current = now ?? Math.floor(Date.now() / 1000);
  const issued = Number(parts[1]);
  return issued <= current + CLOCK_SKEW && current - issued <= COOKIE_MAX_AGE;
}

/**
 * Constant-time string equality. Both sides are hashed first, so the comparison
 * always covers 32 bytes and leaks neither the length nor a matching prefix.
 */
export async function safeEqual(a: string, b: string): Promise<boolean> {
  const [left, right] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(a)),
    crypto.subtle.digest("SHA-256", encoder.encode(b)),
  ]);
  const x = new Uint8Array(left);
  const y = new Uint8Array(right);
  let difference = 0;
  for (let index = 0; index < x.length; index += 1) difference |= x[index] ^ y[index];
  return difference === 0;
}

function readCookie(request: Request, name: string): string | null {
  const header = request.headers.get("cookie");
  if (!header) return null;
  for (const part of header.split(";")) {
    const separator = part.indexOf("=");
    if (separator === -1) continue;
    if (part.slice(0, separator).trim() === name) return part.slice(separator + 1).trim();
  }
  return null;
}

async function bearerMatches(request: Request, secret: string | undefined): Promise<boolean> {
  if (!secret) return false;
  const header = request.headers.get("authorization") ?? "";
  const match = /^Bearer (.+)$/i.exec(header);
  if (!match) return false;
  return safeEqual(match[1].trim(), secret);
}

function baseHeaders(extra: Record<string, string> = {}): Headers {
  return new Headers({
    "X-Robots-Tag": ROBOTS,
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    ...extra,
  });
}

function json(status: number, error: string): Response {
  return new Response(JSON.stringify({ error }), {
    status,
    headers: baseHeaders({ "Content-Type": "application/json" }),
  });
}

function page(status: number, title: string, message: string): Response {
  // Deliberately tiny and self-contained: no scripts, no external requests.
  // The form lets a device be paired by typing the token, which is what an
  // installed home-screen app (no address bar) needs.
  const html = `<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>${title}</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;margin:0;min-height:100vh;display:grid;place-items:center;background:#f6f1ea;color:#3d2e22}
main{max-width:22rem;padding:2rem;text-align:center}
h1{font-size:1.25rem;margin:0 0 .5rem}
input,button{font:inherit;padding:.6rem .8rem;border-radius:.5rem;border:1px solid #b9a898;width:100%;box-sizing:border-box;margin-top:.6rem}
button{background:#3d2e22;color:#fff;border-color:#3d2e22}
</style>
</head>
<body>
<main>
<h1>${title}</h1>
<p>${message}</p>
<form method="get" action="/pair">
<input type="password" name="token" placeholder="Pairing token" autocomplete="off" required>
<button type="submit">Pair this device</button>
</form>
</main>
</body>
</html>`;
  return new Response(html, {
    status,
    headers: baseHeaders({ "Content-Type": "text/html; charset=utf-8" }),
  });
}

function isApi(pathname: string): boolean {
  return pathname === "/api" || pathname.startsWith("/api/");
}

async function pair(request: Request, url: URL, env: GateEnv): Promise<Response> {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return json(405, "Method not allowed");
  }
  const offered = url.searchParams.get("token") ?? "";
  // Always run the comparison, even when the token is missing or unset.
  const matches = await safeEqual(offered, env.PAIRING_TOKEN || "\u0000unset");
  if (!env.PAIRING_TOKEN || !offered || !matches) {
    return page(401, "Pairing failed", "That pairing token is not valid.");
  }
  const cookie = await signDeviceCookie(env.DEVICE_COOKIE_SECRET as string);
  return new Response(null, {
    status: 302,
    headers: baseHeaders({
      Location: "/",
      "Set-Cookie": `${COOKIE_NAME}=${cookie}; Path=/; Max-Age=${COOKIE_MAX_AGE}; HttpOnly; Secure; SameSite=Lax`,
    }),
  });
}

/**
 * Decide what to do with a request. Returns a Response to send immediately, or
 * `null` to let the request continue to the static files / the API function.
 */
export async function gate(request: Request, env: GateEnv): Promise<Response | null> {
  const url = new URL(request.url);
  const pathname = url.pathname;

  if (PUBLIC_PATHS.has(pathname)) return null;

  if (!env.DEVICE_COOKIE_SECRET) {
    // Fail closed: never serve the app from a deployment that has no secret.
    const message = "Access gate is not configured (DEVICE_COOKIE_SECRET)";
    return isApi(pathname) ? json(503, message) : page(503, "Not configured", message);
  }

  if (pathname === "/pair") return pair(request, url, env);

  if (CRON_PATHS.has(pathname) && (await bearerMatches(request, env.CRON_SECRET))) return null;

  if (await verifyDeviceCookie(env.DEVICE_COOKIE_SECRET, readCookie(request, COOKIE_NAME))) return null;

  return isApi(pathname)
    ? json(401, "Unauthorised")
    : page(401, "Device not paired", "This device has not been paired with the household dashboard.");
}

export default async function middleware(request: Request): Promise<Response> {
  const refusal = await gate(request, process.env as GateEnv);
  return refusal ?? next({ headers: { "X-Robots-Tag": ROBOTS } });
}
