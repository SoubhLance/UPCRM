export interface AuthUser {
  email: string;
  role: "admin" | "viewer";
  token: string;
  /** Time in milliseconds when the backend stops accepting the token. */
  expiresAt: number;
}

const STORAGE_KEY = "upcrm.auth";
const EXPIRED_KEY = "upcrm.expired";
export const SESSION_ENDED_EVENT = "upcrm:session-ended";

export function saveSession(user: AuthUser) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(STORAGE_KEY);
}

/** The saved login, or null if there is none or it is too old. */
export function readSession(): AuthUser | null {
  try {
    const user = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
    if (!user) return null;
    if (user.token && user.expiresAt > Date.now()) return user;
  } catch {
    /* broken data: treat it like an old login */
  }
  clearSession();
  sessionStorage.setItem(EXPIRED_KEY, "1");
  return null;
}

/** The backend refused the token, or its time is over. */
export function endSession() {
  clearSession();
  sessionStorage.setItem(EXPIRED_KEY, "1");
  window.dispatchEvent(new Event(SESSION_ENDED_EVENT));
}

export function sessionHasExpired(): boolean {
  return sessionStorage.getItem(EXPIRED_KEY) === "1";
}

export function forgetExpired() {
  sessionStorage.removeItem(EXPIRED_KEY);
}
