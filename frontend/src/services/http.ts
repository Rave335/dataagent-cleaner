import axios, { type AxiosRequestConfig, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";

import { useAuthStore } from "@/stores/auth";
import type { ApiResponse, AuthTokenPayload } from "@/types/api";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");

const http = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000
});

const refreshClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000
});

let refreshPromise: Promise<string | null> | null = null;

function buildRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}`;
}

async function refreshAccessToken(): Promise<string | null> {
  const { refreshToken, setSession, clearSession } = useAuthStore.getState();
  if (!refreshToken) {
    clearSession();
    return null;
  }

  if (!refreshPromise) {
    refreshPromise = refreshClient
      .post<ApiResponse<AuthTokenPayload>>("/auth/refresh", {
        refresh_token: refreshToken
      })
      .then((response) => {
        setSession(response.data.data);
        return response.data.data.access_token;
      })
      .catch(() => {
        clearSession();
        return null;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }

  return refreshPromise;
}

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const { accessToken } = useAuthStore.getState();
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  config.headers["X-Request-ID"] = buildRequestId();
  return config;
});

http.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config as (AxiosRequestConfig & { _retry?: boolean }) | undefined;
    const requestUrl = String(originalRequest?.url || "");
    const canRefresh =
      error.response?.status === 401 &&
      !originalRequest?._retry &&
      !requestUrl.includes("/auth/token") &&
      !requestUrl.includes("/auth/refresh");

    if (canRefresh && originalRequest) {
      originalRequest._retry = true;
      const accessToken = await refreshAccessToken();
      if (accessToken) {
        originalRequest.headers = {
          ...(originalRequest.headers || {}),
          Authorization: `Bearer ${accessToken}`
        };
        return http.request(originalRequest);
      }
    }

    return Promise.reject(error);
  }
);

export async function unwrapData<T>(request: Promise<AxiosResponse<ApiResponse<T>>>): Promise<T> {
  const response = await request;
  return response.data.data;
}

export { API_BASE_URL, http };
