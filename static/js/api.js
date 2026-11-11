/* =========================================================================
   API client + penyimpanan sesi
   ========================================================================= */

const TOKEN_KEY = "bisa.token";
const USER_KEY = "bisa.user";
const DEFAULT_TIMEOUT_MS = 15000;

function readStorage(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function readStoredUser() {
  try {
    return JSON.parse(readStorage(USER_KEY) || "null");
  } catch {
    // Data localStorage bisa korup (mis. versi lama). Jangan biarkan satu
    // nilai rusak membuat seluruh aplikasi gagal dimuat.
    return null;
  }
}

export const session = {
  token: readStorage(TOKEN_KEY) || null,
  user: readStoredUser(),
};

export function setSession(token, user) {
  session.token = token;
  session.user = user;
  try {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch {
    /* mode privat / storage penuh: sesi tetap hidup di memori */
  }
}

export function clearSession() {
  session.token = null;
  session.user = null;
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  } catch {
    /* abaikan */
  }
}

export class ApiError extends Error {
  constructor(message, status, fields = {}) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}

// Cegah double submit (klik bayar/setujui dua kali). Hanya untuk request yang
// mengubah data; GET tetap boleh paralel.
const inFlight = new Set();

export async function api(path, options = {}) {
  const { method = "GET", body, auth = true, timeout = DEFAULT_TIMEOUT_MS } = options;
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth && session.token) headers.Authorization = `Bearer ${session.token}`;

  const requestKey = `${method} ${path}`;
  if (method !== "GET") {
    if (inFlight.has(requestKey)) {
      throw new ApiError("Permintaan sebelumnya masih diproses. Mohon tunggu.", 0);
    }
    inFlight.add(requestKey);
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);

  try {
    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (error) {
      if (error && error.name === "AbortError") {
        throw new ApiError("Server terlalu lama merespons. Coba lagi.", 0);
      }
      throw new ApiError("Tidak dapat terhubung ke server. Periksa koneksi Anda.", 0);
    }

    let payload = null;
    const text = await response.text();
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = { error: text };
      }
    }

    if (!response.ok) {
      if (response.status === 401 && auth && session.token) {
        clearSession();
        if (!location.hash.startsWith("#/login")) {
          location.hash = "#/login";
        }
      }
      throw new ApiError(
        (payload && payload.error) || "Terjadi kesalahan tak terduga.",
        response.status,
        (payload && payload.fields) || {},
      );
    }

    return payload;
  } finally {
    window.clearTimeout(timer);
    if (method !== "GET") inFlight.delete(requestKey);
  }
}
