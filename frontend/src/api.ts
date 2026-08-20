const API_BASE = import.meta.env.VITE_API_BASE_URL as string;
export const PUBLIC_BASE = (import.meta.env.VITE_PUBLIC_BASE_URL as string) || API_BASE;

const TOKEN_KEY = "access_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

async function parseError(res: Response): Promise<{ detail?: string }> {
  try {
    return (await res.json()) as { detail?: string };
  } catch {
    return {};
  }
}

export type UserPublic = { id: number; email: string };
export type ShortLink = {
  id: number;
  short_code: string;
  target_url: string;
  click_count: number;
  created_at: string;
};

export async function register(email: string, password: string): Promise<UserPublic> {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    const err = await parseError(res);
    throw new Error(err.detail ?? `Register failed (${res.status})`);
  }
  return res.json() as Promise<UserPublic>;
}

export async function login(email: string, password: string): Promise<string> {
  const body = new URLSearchParams();
  body.set("username", email);
  body.set("password", password);
  const res = await fetch(`${API_BASE}/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  if (!res.ok) {
    const err = await parseError(res);
    throw new Error(err.detail ?? `Login failed (${res.status})`);
  }
  const data = (await res.json()) as { access_token: string };
  setToken(data.access_token);
  return data.access_token;
}

export async function fetchMe(): Promise<UserPublic> {
  const token = getToken();
  if (!token) throw new Error("Not authenticated");
  const res = await fetch(`${API_BASE}/users/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    clearToken();
    throw new Error("Session expired");
  }
  return res.json() as Promise<UserPublic>;
}

export async function listUrls(): Promise<ShortLink[]> {
  const token = getToken();
  if (!token) throw new Error("Not authenticated");
  const res = await fetch(`${API_BASE}/urls`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Failed to load links");
  return res.json() as Promise<ShortLink[]>;
}

export async function createUrl(url: string): Promise<ShortLink> {
  const token = getToken();
  if (!token) throw new Error("Not authenticated");
  const res = await fetch(`${API_BASE}/urls`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ url }),
  });
  if (!res.ok) {
    const err = await parseError(res);
    throw new Error(err.detail ?? `Create failed (${res.status})`);
  }
  return res.json() as Promise<ShortLink>;
}
