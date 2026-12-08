import { afterEach, beforeEach, describe, expect, it } from "vitest";

import middleware, {
  COOKIE_MAX_AGE,
  COOKIE_NAME,
  gate,
  safeEqual,
  signDeviceCookie,
  verifyDeviceCookie,
} from "./middleware";

const SECRET = "test-secret-please-change";
// Shared with backend/tests/test_device_auth.py: both implementations must agree.
const KNOWN_COOKIE = "v1.1765000000.rHaY0bbpToCPcPxZIbopY63MDk8m1Nhi2lBPkeTnbtU";

const ENV = {
  DEVICE_COOKIE_SECRET: SECRET,
  PAIRING_TOKEN: "pair-me-0123456789",
  CRON_SECRET: "cron-secret-0123456789",
};

const ORIGIN = "https://woodcote.example";

function request(path: string, init: RequestInit & { cookie?: string } = {}): Request {
  const headers = new Headers(init.headers);
  if (init.cookie) headers.set("cookie", init.cookie);
  return new Request(`${ORIGIN}${path}`, { ...init, headers });
}

async function pairedCookie(secret = SECRET): Promise<string> {
  return `${COOKIE_NAME}=${await signDeviceCookie(secret)}`;
}

describe("device cookie signing", () => {
  it("matches the test vector shared with the FastAPI implementation", async () => {
    expect(await signDeviceCookie(SECRET, 1765000000)).toBe(KNOWN_COOKIE);
    expect(await verifyDeviceCookie(SECRET, KNOWN_COOKIE, 1765000060)).toBe(true);
  });

  it("round-trips a freshly signed cookie", async () => {
    const value = await signDeviceCookie(SECRET);
    expect(value).toMatch(/^v1\.\d+\.[A-Za-z0-9_-]{43}$/);
    expect(await verifyDeviceCookie(SECRET, value)).toBe(true);
  });

  it("rejects another secret, tampering and malformed values", async () => {
    const now = 1765000100;
    expect(await verifyDeviceCookie("another-secret", KNOWN_COOKIE, now)).toBe(false);
    expect(await verifyDeviceCookie(SECRET, KNOWN_COOKIE.replace("1765000000", "1765000001"), now)).toBe(false);
    expect(await verifyDeviceCookie(SECRET, `${KNOWN_COOKIE.slice(0, -1)}A`, now)).toBe(false);
    expect(await verifyDeviceCookie(SECRET, KNOWN_COOKIE.replace("v1.", "v2."), now)).toBe(false);
    for (const junk of [null, undefined, "", "v1", "v1.abc.def", "a.b.c.d", "v1.1765000000.***"]) {
      expect(await verifyDeviceCookie(SECRET, junk, now)).toBe(false);
    }
    expect(await verifyDeviceCookie("", KNOWN_COOKIE, now)).toBe(false);
    expect(await verifyDeviceCookie(undefined, KNOWN_COOKIE, now)).toBe(false);
  });

  it("rejects expired and future-dated cookies", async () => {
    const issued = 1765000000;
    const value = await signDeviceCookie(SECRET, issued);
    expect(await verifyDeviceCookie(SECRET, value, issued + COOKIE_MAX_AGE)).toBe(true);
    expect(await verifyDeviceCookie(SECRET, value, issued + COOKIE_MAX_AGE + 1)).toBe(false);
    expect(await verifyDeviceCookie(SECRET, value, issued - 3600)).toBe(false);
  });

  it("safeEqual compares whole strings", async () => {
    expect(await safeEqual("abc", "abc")).toBe(true);
    expect(await safeEqual("abc", "abd")).toBe(false);
    expect(await safeEqual("abc", "abcd")).toBe(false);
    expect(await safeEqual("", "")).toBe(true);
  });
});

describe("refusal without a cookie", () => {
  it("gives pages a minimal 401 page", async () => {
    for (const path of ["/", "/settings", "/index.html", "/assets/index-abc123.js", "/idle/waterfall.jpg"]) {
      const response = await gate(request(path), ENV);
      expect(response?.status, path).toBe(401);
      expect(response?.headers.get("content-type")).toContain("text/html");
      expect(response?.headers.get("x-robots-tag")).toBe("noindex, nofollow");
      expect(response?.headers.get("cache-control")).toBe("no-store");
    }
    const body = await (await gate(request("/"), ENV))!.text();
    expect(body).toContain("Device not paired");
    expect(body).not.toContain("<script");
    expect(body).not.toContain(ENV.PAIRING_TOKEN);
  });

  it("gives API requests 401 JSON", async () => {
    for (const path of ["/api/v1/members", "/api", "/api/v1/email/callback/gmail?code=x"]) {
      const response = await gate(request(path, { method: path === "/api" ? "GET" : "POST" }), ENV);
      expect(response?.status, path).toBe(401);
      expect(response?.headers.get("content-type")).toBe("application/json");
      expect(await response?.json()).toEqual({ error: "Unauthorised" });
      expect(response?.headers.get("x-robots-tag")).toBe("noindex, nofollow");
    }
  });

  it("refuses forged, foreign and expired cookies", async () => {
    const forged = await pairedCookie("not-the-secret");
    expect((await gate(request("/", { cookie: forged }), ENV))?.status).toBe(401);
    expect((await gate(request("/api/v1/tasks", { cookie: forged }), ENV))?.status).toBe(401);

    const expired = `${COOKIE_NAME}=${await signDeviceCookie(SECRET, 1000000000)}`;
    expect((await gate(request("/", { cookie: expired }), ENV))?.status).toBe(401);

    const wrongName = `woodcote-device=${await signDeviceCookie(SECRET)}`;
    expect((await gate(request("/", { cookie: wrongName }), ENV))?.status).toBe(401);
  });

  it("lets robots.txt and the install icons through", async () => {
    for (const path of ["/robots.txt", "/manifest.json", "/homeos-app-icon.png"]) {
      expect(await gate(request(path), ENV), path).toBeNull();
    }
  });

  it("fails closed when the cookie secret is not configured", async () => {
    const env = { ...ENV, DEVICE_COOKIE_SECRET: "" };
    expect((await gate(request("/"), env))?.status).toBe(503);
    expect((await gate(request("/api/v1/members"), env))?.status).toBe(503);
    expect((await gate(request(`/pair?token=${ENV.PAIRING_TOKEN}`), env))?.status).toBe(503);
    expect(
      (await gate(request("/api/health", { headers: { authorization: `Bearer ${ENV.CRON_SECRET}` } }), env))?.status,
    ).toBe(503);
  });
});

describe("a paired device", () => {
  it("is let through to pages and the API", async () => {
    const cookie = await pairedCookie();
    for (const path of ["/", "/settings", "/assets/app.js", "/api/v1/members", "/api/health"]) {
      expect(await gate(request(path, { cookie }), ENV), path).toBeNull();
    }
  });

  it("is found among other cookies", async () => {
    const cookie = `theme=dark; ${await pairedCookie()}; other=1`;
    expect(await gate(request("/", { cookie }), ENV)).toBeNull();
  });

  it("is revoked when DEVICE_COOKIE_SECRET is rotated", async () => {
    const cookie = await pairedCookie();
    const rotated = { ...ENV, DEVICE_COOKIE_SECRET: "a-new-secret" };
    expect((await gate(request("/", { cookie }), rotated))?.status).toBe(401);
    expect((await gate(request("/api/v1/members", { cookie }), rotated))?.status).toBe(401);
  });
});

describe("GET /pair", () => {
  it("sets the device cookie and redirects to / for the right token", async () => {
    const response = await gate(request(`/pair?token=${ENV.PAIRING_TOKEN}`), ENV);
    expect(response?.status).toBe(302);
    expect(response?.headers.get("location")).toBe("/");
    expect(response?.headers.get("cache-control")).toBe("no-store");
    expect(response?.headers.get("referrer-policy")).toBe("no-referrer");

    const setCookie = response!.headers.get("set-cookie")!;
    const [pairPart, ...attributes] = setCookie.split("; ");
    expect(pairPart.startsWith(`${COOKIE_NAME}=v1.`)).toBe(true);
    expect(attributes).toEqual(["Path=/", "Max-Age=34560000", "HttpOnly", "Secure", "SameSite=Lax"]);
    expect(setCookie).not.toContain("Domain=");

    // The issued cookie opens the gate.
    expect(await gate(request("/", { cookie: pairPart }), ENV)).toBeNull();
    expect(await gate(request("/api/v1/tasks", { cookie: pairPart }), ENV)).toBeNull();
  });

  it("refuses a wrong, partial, empty or missing token", async () => {
    const attempts = [
      "/pair",
      "/pair?token=",
      "/pair?token=wrong",
      `/pair?token=${ENV.PAIRING_TOKEN.slice(0, -1)}`,
      `/pair?token=${ENV.PAIRING_TOKEN}x`,
      `/pair?token=${ENV.PAIRING_TOKEN.toUpperCase()}`,
      `/pair?Token=${ENV.PAIRING_TOKEN}`,
    ];
    for (const path of attempts) {
      const response = await gate(request(path), ENV);
      expect(response?.status, path).toBe(401);
      expect(response?.headers.get("set-cookie"), path).toBeNull();
      expect(await response?.text()).toContain("Pairing failed");
    }
  });

  it("refuses everything when PAIRING_TOKEN is not set", async () => {
    for (const token of [undefined, ""]) {
      const env = { ...ENV, PAIRING_TOKEN: token };
      expect((await gate(request("/pair?token="), env))?.status).toBe(401);
      expect((await gate(request("/pair?token=undefined"), env))?.status).toBe(401);
      expect((await gate(request("/pair"), env))?.status).toBe(401);
    }
  });

  it("does not accept the cron secret or a POST", async () => {
    expect((await gate(request(`/pair?token=${ENV.CRON_SECRET}`), ENV))?.status).toBe(401);
    const post = await gate(request(`/pair?token=${ENV.PAIRING_TOKEN}`, { method: "POST" }), ENV);
    expect(post?.status).toBe(405);
    expect(post?.headers.get("set-cookie")).toBeNull();
  });

  it("only pairs on the exact /pair path", async () => {
    expect((await gate(request(`/pair/x?token=${ENV.PAIRING_TOKEN}`), ENV))?.status).toBe(401);
    expect((await gate(request(`/api/pair?token=${ENV.PAIRING_TOKEN}`), ENV))?.status).toBe(401);
  });
});

describe("cron bearer", () => {
  const bearer = { authorization: `Bearer ${ENV.CRON_SECRET}` };

  it("is accepted on /api/cron/tick and /api/health without a cookie", async () => {
    expect(await gate(request("/api/cron/tick", { method: "POST", headers: bearer }), ENV)).toBeNull();
    expect(await gate(request("/api/health", { headers: bearer }), ENV)).toBeNull();
  });

  it("is not accepted anywhere else", async () => {
    for (const path of ["/", "/api/v1/members", "/api/cron", "/api/cron/tick/", "/api/health/x", "/API/health"]) {
      expect((await gate(request(path, { headers: bearer }), ENV))?.status, path).toBe(401);
    }
  });

  it("rejects a wrong or malformed bearer", async () => {
    const wrong = [
      "Bearer nope",
      `Bearer ${ENV.CRON_SECRET}x`,
      `Bearer ${ENV.CRON_SECRET.slice(0, -1)}`,
      `Basic ${ENV.CRON_SECRET}`,
      ENV.CRON_SECRET,
      "Bearer ",
      `Bearer ${ENV.PAIRING_TOKEN}`,
    ];
    for (const authorization of wrong) {
      const response = await gate(request("/api/cron/tick", { method: "POST", headers: { authorization } }), ENV);
      expect(response?.status, authorization).toBe(401);
      expect(await response?.json()).toEqual({ error: "Unauthorised" });
    }
  });

  it("is refused when CRON_SECRET is not set", async () => {
    const env = { ...ENV, CRON_SECRET: "" };
    const response = await gate(request("/api/health", { headers: { authorization: "Bearer " } }), env);
    expect(response?.status).toBe(401);
    expect((await gate(request("/api/health", { headers: { authorization: "Bearer undefined" } }), env))?.status).toBe(401);
  });
});

describe("default export (what Vercel invokes)", () => {
  const saved = { ...process.env };

  beforeEach(() => {
    Object.assign(process.env, ENV);
  });

  afterEach(() => {
    for (const key of Object.keys(ENV)) delete process.env[key];
    Object.assign(process.env, saved);
  });

  it("reads secrets from the environment and refuses strangers", async () => {
    const response = await middleware(request("/"));
    expect(response.status).toBe(401);
    expect((await middleware(request("/api/v1/members"))).status).toBe(401);
  });

  it("continues the request for a paired device and tags it noindex", async () => {
    const response = await middleware(request("/", { cookie: await pairedCookie() }));
    // `next()` from @vercel/functions signals "continue" with this header.
    expect(response.headers.get("x-middleware-next")).toBe("1");
    expect(response.headers.get("x-robots-tag")).toBe("noindex, nofollow");
  });

  it("pairs through the full path", async () => {
    const response = await middleware(request(`/pair?token=${ENV.PAIRING_TOKEN}`));
    expect(response.status).toBe(302);
    expect(response.headers.get("set-cookie")).toContain(`${COOKIE_NAME}=v1.`);
  });
});
