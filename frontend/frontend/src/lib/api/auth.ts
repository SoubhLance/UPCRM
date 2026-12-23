import { api } from "./client";

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  email: string;
  role: "admin" | "viewer";
}

export async function loginRequest(email: string, password: string): Promise<LoginResponse> {
  const { data } = await api.post<LoginResponse>("/auth/login", { email, password });
  return data;
}
