const ALLOWED_CLIENTS = {
  REDWOLF: "PY-POST/REDWOLF/XLS.csv",
  ASIS: "PY-POST/ASIS/XLS.csv",
};
const SESSION_TTL = 60 * 60 * 8;
const GH_HEADERS = {
  "Accept": "application/vnd.github+json",
  "X-GitHub-Api-Version": "2022-11-28",
  "User-Agent": "py-post-worker",
};

// ── Browser helpers ────────────────────────────────────────────────────────

function cors(request, env) {
  const origin = request.headers.get("Origin");
  const headers = new Headers({
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  });
  if (origin === env.PAGES_ORIGIN) headers.set("Access-Control-Allow-Origin", origin);
  return headers;
}

function json(request, env, data, status = 200) {
  const headers = cors(request, env);
  headers.set("Content-Type", "application/json; charset=utf-8");
  headers.set("Cache-Control", "no-store");
  return new Response(JSON.stringify(data), { status, headers });
}

function sessionId(request) {
  const value = request.headers.get("Authorization") || "";
  const match = value.match(/^Bearer ([a-f0-9]{64})$/i);
  return match?.[1] || "";
}

async function getSession(request, env) {
  const id = sessionId(request);
  if (!id) return null;
  const value = await env.SESSIONS.get(`session:${id}`, "json");
  if (!value) return null;
  if (value.expiresAt && value.expiresAt < Date.now() + 60_000) {
    const refreshed = await refreshToken(value, env);
    if (!refreshed) {
      await env.SESSIONS.delete(`session:${id}`);
      return null;
    }
    await env.SESSIONS.put(`session:${id}`, JSON.stringify(refreshed), { expirationTtl: SESSION_TTL });
    return refreshed;
  }
  return value;
}

async function refreshToken(session, env) {
  if (!session.refreshToken) return null;
  const response = await fetch("https://github.com/login/oauth/access_token", {
    method: "POST",
    headers: { "Accept": "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({
      client_id: env.GITHUB_CLIENT_ID,
      client_secret: env.GITHUB_CLIENT_SECRET,
      grant_type: "refresh_token",
      refresh_token: session.refreshToken,
    }),
  });
  const data = await response.json();
  if (!response.ok || !data.access_token) return null;
  return {
    accessToken: data.access_token,
    refreshToken: data.refresh_token || session.refreshToken,
    expiresAt: Date.now() + (Number(data.expires_in || 0) * 1000),
  };
}

function bytesToBase64(bytes) {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

function decodeContent(content) {
  const binary = atob(content.replace(/\s/g, ""));
  const bytes = Uint8Array.from(binary, ch => ch.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

function parseCSV(text) {
  const rows = [];
  let row = [], value = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { value += '"'; i++; }
      else if (ch === '"') quoted = false;
      else value += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") { row.push(value); value = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(value); value = "";
      if (row.some(field => field !== "")) rows.push(row);
      row = [];
    } else value += ch;
  }
  if (value !== "" || row.length) { row.push(value); rows.push(row); }
  return rows;
}

function serializeCSV(rows) {
  const quote = value => `"${String(value ?? "").replace(/"/g, '""')}"`;
  return rows.map(row => row.map(quote).join(",")).join("\n") + "\n";
}

async function githubFile(env, path, token) {
  const url = `https://api.github.com/repos/jayreck996/XLS/contents/${path}`;
  const response = await fetch(url, {
    headers: {
      "Authorization": `Bearer ${token}`,
      ...GH_HEADERS,
    },
  });
  if (!response.ok) throw new Error(`GitHub read failed (${response.status})`);
  return response.json();
}

async function readCSV(request, env, url) {
  const session = await getSession(request, env);
  if (!session) return json(request, env, { error: "Sign in with GitHub to view this private data." }, 401);
  const client = (url.searchParams.get("client") || "").toUpperCase();
  const path = ALLOWED_CLIENTS[client];
  if (!path) return json(request, env, { error: "Unknown client." }, 400);
  try {
    const file = await githubFile(env, path, session.accessToken);
    return json(request, env, { text: decodeContent(file.content), sha: file.sha });
  } catch (error) {
    return json(request, env, { error: error.message }, 502);
  }
}

async function writeFeedback(request, env) {
  if (request.headers.get("Origin") !== env.PAGES_ORIGIN) return json(request, env, { error: "Origin denied." }, 403);
  const session = await getSession(request, env);
  if (!session) return json(request, env, { error: "Sign in with GitHub first." }, 401);
  let body;
  try { body = await request.json(); }
  catch { return json(request, env, { error: "Invalid JSON." }, 400); }
  const client = String(body.client || "").toUpperCase();
  const path = ALLOWED_CLIENTS[client];
  const item = String(body.item || "");
  const result = String(body.result ?? "");
  const comment = String(body.comment ?? "").slice(0, 2000);
  if (!path || !item || !["", "win", "tie", "lost"].includes(result)) {
    return json(request, env, { error: "Invalid feedback request." }, 400);
  }
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const file = await githubFile(env, path, session.accessToken);
      const rows = parseCSV(decodeContent(file.content));
      const headers = rows[0] || [];
      const itemColumn = headers.indexOf("item");
      const feedbackColumn = headers.indexOf("feedback");
      const commentColumn = headers.indexOf("feedback-comment");
      const target = rows.slice(1).find(row => row[itemColumn] === item);
      if (!target || itemColumn < 0 || feedbackColumn < 0 || commentColumn < 0) {
        return json(request, env, { error: "Post or feedback columns not found." }, 422);
      }
      target[feedbackColumn] = result;
      target[commentColumn] = result ? comment : "";
      const response = await fetch(`https://api.github.com/repos/jayreck996/XLS/contents/${path}`, {
        method: "PUT",
        headers: {
          "Authorization": `Bearer ${session.accessToken}`,
          "Content-Type": "application/json",
          ...GH_HEADERS,
        },
        body: JSON.stringify({
          message: `py-post feedback: ${item} -> ${result || "cleared"}`,
          content: bytesToBase64(new TextEncoder().encode(serializeCSV(rows))),
          sha: file.sha,
        }),
      });
      if (response.status === 409 || response.status === 422) continue;
      if (!response.ok) return json(request, env, { error: `GitHub write failed (${response.status}).` }, 502);
      return json(request, env, { ok: true, result, comment });
    } catch (error) {
      return json(request, env, { error: error.message }, 502);
    }
  }
  return json(request, env, { error: "CSV changed repeatedly; please retry." }, 409);
}

// ── GitHub App helpers (server-to-server) ──────────────────────────────────

function serverAuth(request, env) {
  const secret = request.headers.get("X-Server-Secret");
  return !!(secret && secret === env.SERVER_SHARED_SECRET);
}

function derTag(tag, content) {
  const len = content.length;
  const lenBytes = len < 128 ? [len] : len < 256 ? [0x81, len] : [0x82, (len >> 8) & 0xff, len & 0xff];
  const out = new Uint8Array(1 + lenBytes.length + len);
  out[0] = tag;
  out.set(lenBytes, 1);
  out.set(content, 1 + lenBytes.length);
  return out;
}

function pkcs1ToPkcs8(pkcs1Der) {
  const algId = new Uint8Array([0x30,0x0d,0x06,0x09,0x2a,0x86,0x48,0x86,0xf7,0x0d,0x01,0x01,0x01,0x05,0x00]);
  const version = new Uint8Array([0x02, 0x01, 0x00]);
  const octet = derTag(0x04, pkcs1Der);
  const inner = new Uint8Array(version.length + algId.length + octet.length);
  inner.set(version); inner.set(algId, version.length); inner.set(octet, version.length + algId.length);
  return derTag(0x30, inner);
}

async function createAppJWT(env) {
  const pem = env.APP_PRIVATE_KEY;
  const b64 = pem.replace(/-----[^-]+-----/g, "").replace(/\s/g, "");
  let der = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  if (pem.includes("RSA PRIVATE KEY")) der = pkcs1ToPkcs8(der);
  const key = await crypto.subtle.importKey(
    "pkcs8", der.buffer,
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false, ["sign"]
  );
  const now = Math.floor(Date.now() / 1000);
  const b64u = obj => btoa(JSON.stringify(obj))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=/g, "");
  const header = b64u({ alg: "RS256", typ: "JWT" });
  const payload = b64u({ iat: now - 60, exp: now + 600, iss: String(env.APP_ID) });
  const sigInput = `${header}.${payload}`;
  const sigBuf = await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(sigInput)
  );
  const sigBytes = new Uint8Array(sigBuf);
  let sigBinary = "";
  for (let i = 0; i < sigBytes.length; i++) sigBinary += String.fromCharCode(sigBytes[i]);
  const sigB64u = btoa(sigBinary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=/g, "");
  return `${sigInput}.${sigB64u}`;
}

async function mintInstallationToken(env, repos, permission = "write") {
  const jwt = await createAppJWT(env);
  const body = {};
  if (repos) body.repositories = repos.split(",").map(r => r.trim()).filter(Boolean);
  if (permission) body.permissions = { contents: permission };
  const resp = await fetch(
    `https://api.github.com/app/installations/${env.APP_INSTALLATION_ID}/access_tokens`,
    {
      method: "POST",
      headers: { "Authorization": `Bearer ${jwt}`, "Content-Type": "application/json", ...GH_HEADERS },
      body: JSON.stringify(body),
    }
  );
  if (!resp.ok) {
    const err = await resp.text();
    throw new Error(`installation token mint failed (${resp.status}): ${err.slice(0, 200)}`);
  }
  const data = await resp.json();
  return { token: data.token, expiresAt: data.expires_at };
}

async function fetchYmlRules(env, client) {
  const { token } = await mintInstallationToken(env, "YML", "read");
  const resp = await fetch(
    `https://api.github.com/repos/${env.GITHUB_OWNER}/YML/contents/PY-POST/${client}/YML.yml`,
    { headers: { "Authorization": `Bearer ${token}`, "Accept": "application/vnd.github.raw+json", ...GH_HEADERS } }
  );
  if (!resp.ok) throw new Error(`YML fetch failed (${resp.status})`);
  const text = await resp.text();
  // Block scalar (| or >): collect indented lines after the key
  const blockMatch = text.match(/^\s*generate_post_rules:\s*[|>][-+]?\s*\n((?:[ \t]+[^\n]*\n?)+)/m);
  if (blockMatch) {
    const lines = blockMatch[1].split('\n').filter(l => l.trim());
    const indent = lines[0]?.match(/^(\s+)/)?.[1]?.length ?? 0;
    return lines.map(l => l.slice(indent)).join('\n').trim();
  }
  // Single-line (quoted or bare)
  const m = text.match(/^\s*generate_post_rules:\s*["']?(.*?)["']?\s*$/m);
  return m ? m[1].trim() : "";
}

// ── Router ─────────────────────────────────────────────────────────────────

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(request, env) });

    // Server-to-server endpoints — X-Server-Secret required, no Origin check
    if (url.pathname === "/api/installation-token" && request.method === "GET") {
      if (!serverAuth(request, env)) return json(request, env, { error: "Unauthorized." }, 401);
      const repos = url.searchParams.get("repos") || "";
      const permission = url.searchParams.get("permission") || "write";
      try {
        return json(request, env, await mintInstallationToken(env, repos, permission));
      } catch (e) {
        return json(request, env, { error: e.message }, 502);
      }
    }

    if (url.pathname === "/api/yml-rules" && request.method === "GET") {
      if (!serverAuth(request, env)) return json(request, env, { error: "Unauthorized." }, 401);
      const client = (url.searchParams.get("client") || "").toUpperCase();
      if (!ALLOWED_CLIENTS[client]) return json(request, env, { error: "Unknown client." }, 400);
      try {
        return json(request, env, { rules: await fetchYmlRules(env, client) });
      } catch (e) {
        return json(request, env, { error: e.message }, 502);
      }
    }

    // Browser-only gate
    if (request.headers.get("Origin") && request.headers.get("Origin") !== env.PAGES_ORIGIN) {
      return json(request, env, { error: "Origin denied." }, 403);
    }

    if (url.pathname === "/auth/login" && request.method === "GET") {
      const stateBytes = crypto.getRandomValues(new Uint8Array(32));
      const state = [...stateBytes].map(value => value.toString(16).padStart(2, "0")).join("");
      const client = (url.searchParams.get("client") || "").toUpperCase();
      if (!ALLOWED_CLIENTS[client]) return new Response("Unknown client.", { status: 400 });
      await env.SESSIONS.put(`state:${state}`, client, { expirationTtl: 600 });
      const authorize = new URL("https://github.com/login/oauth/authorize");
      authorize.searchParams.set("client_id", env.GITHUB_CLIENT_ID);
      authorize.searchParams.set("redirect_uri", `${url.origin}/auth/callback`);
      authorize.searchParams.set("scope", "repo");
      authorize.searchParams.set("state", state);
      return Response.redirect(authorize.toString(), 302);
    }

    if (url.pathname === "/auth/callback" && request.method === "GET") {
      const state = url.searchParams.get("state") || "";
      const client = state && await env.SESSIONS.get(`state:${state}`);
      if (!client || url.searchParams.has("error")) return Response.redirect(`${env.PAGES_RETURN_URL}?auth=failed`, 302);
      await env.SESSIONS.delete(`state:${state}`);
      const tokenResponse = await fetch("https://github.com/login/oauth/access_token", {
        method: "POST",
        headers: { "Accept": "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({
          client_id: env.GITHUB_CLIENT_ID,
          client_secret: env.GITHUB_CLIENT_SECRET,
          code: url.searchParams.get("code"),
          redirect_uri: `${url.origin}/auth/callback`,
        }),
      });
      const token = await tokenResponse.json();
      if (!tokenResponse.ok || !token.access_token) return Response.redirect(`${env.PAGES_RETURN_URL}?auth=failed`, 302);
      const idBytes = crypto.getRandomValues(new Uint8Array(32));
      const id = [...idBytes].map(value => value.toString(16).padStart(2, "0")).join("");
      const session = {
        accessToken: token.access_token,
        refreshToken: token.refresh_token || "",
        expiresAt: token.expires_in ? Date.now() + Number(token.expires_in) * 1000 : 0,
      };
      await env.SESSIONS.put(`session:${id}`, JSON.stringify(session), { expirationTtl: SESSION_TTL });
      return Response.redirect(`${env.PAGES_RETURN_URL}#${client}&gh_session=${id}`, 302);
    }

    if (url.pathname === "/auth/logout" && request.method === "POST") {
      const id = sessionId(request);
      if (id) await env.SESSIONS.delete(`session:${id}`);
      return json(request, env, { ok: true });
    }

    if (url.pathname === "/api/session" && request.method === "GET") {
      const session = await getSession(request, env);
      return json(request, env, { authenticated: !!session });
    }

    if (url.pathname === "/api/csv" && request.method === "GET") return readCSV(request, env, url);
    if (url.pathname === "/api/feedback" && request.method === "POST") return writeFeedback(request, env);

    return json(request, env, { error: "Not found." }, 404);
  },
};
