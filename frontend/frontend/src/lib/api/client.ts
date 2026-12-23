import axios from "axios";
import { endSession, readSession } from "@/lib/session";
import { API_BASE_URL } from "./config";

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

api.interceptors.request.use((config) => {
  const token = readSession()?.token;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    // The login is missing or too old: go back to the login page
    if (err?.response?.status === 401 && err.config?.url !== "/auth/login") endSession();
    return Promise.reject(err);
  },
);

/** The error text from the backend, or a fallback. */
export function apiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    if (!err.response) return "The server does not answer. Check that the backend is running.";
    const detail = err.response.data?.detail;
    if (typeof detail === "string") return detail;
    // A field that is not allowed, for example "Value error, The name is missing"
    const first = Array.isArray(detail) ? detail[0] : undefined;
    if (typeof first?.msg === "string") return first.msg.replace(/^Value error, /, "");
  }
  return fallback;
}
