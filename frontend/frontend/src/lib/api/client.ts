import axios from "axios";
import { API_BASE_URL } from "./config";

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

export const AUTH_STORAGE_KEY = "upcrm.auth";

function storedToken(): string | undefined {
  try {
    return JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY) || "{}").token;
  } catch {
    return undefined;
  }
}

api.interceptors.request.use((config) => {
  const token = storedToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    // The login is missing or too old: go back to the login page
    if (err?.response?.status === 401 && err.config?.url !== "/auth/login") {
      localStorage.removeItem(AUTH_STORAGE_KEY);
      window.location.assign("/login");
    }
    return Promise.reject(err);
  },
);

/** The error text from the backend, or a fallback. */
export function apiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}
