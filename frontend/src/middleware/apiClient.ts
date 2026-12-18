import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";
import { appConfig } from "@/config/app.config";
import { useAuthStore } from "@/shared/stores/useAuthStore";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { AuthTokensResponse } from "@/shared/types/api";

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
  _silentError?: boolean;
}

interface BackendErrorEnvelope {
  success?: boolean;
  error?: {
    code?: string;
    message?: string;
    request_id?: string;
  };
}

export const apiClient = axios.create({
  baseURL: `${appConfig.apiBaseUrl}/api/v1`,
  timeout: 25000,
  headers: {
    "Content-Type": "application/json",
  },
});

// Single-flight refresh queue preventing duplicate /auth/refresh storms on concurrent 401s
let isRefreshing = false;
let failedQueue: Array<{
  resolve: (token: string) => void;
  reject: (err: unknown) => void;
}> = [];

function processQueue(error: unknown, token: string | null = null): void {
  failedQueue.forEach((p) => {
    if (error) p.reject(error);
    else if (token) p.resolve(token);
  });
  failedQueue = [];
}

// Request Middleware: Attach Bearer JWT token
apiClient.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Response Middleware: Auto-refresh on 401 + Standardized Error Toast
apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<BackendErrorEnvelope>) => {
    const originalRequest = error.config as RetryableConfig | undefined;
    const status = error.response?.status;

    const isAuthPath =
      originalRequest?.url?.includes("/auth/login") ||
      originalRequest?.url?.includes("/auth/register") ||
      originalRequest?.url?.includes("/auth/refresh");

    if (status === 401 && originalRequest && !originalRequest._retry && !isAuthPath) {
      const refreshToken = useAuthStore.getState().refreshToken;
      if (!refreshToken) {
        useAuthStore.getState().clearAuth();
        return Promise.reject(error);
      }

      if (isRefreshing) {
        return new Promise<string>((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        }).then((newToken) => {
          originalRequest.headers.Authorization = `Bearer ${newToken}`;
          return apiClient(originalRequest);
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        const resp = await axios.post<AuthTokensResponse>(
          `${appConfig.apiBaseUrl}/api/v1/auth/refresh`,
          { refresh_token: refreshToken }
        );
        const { access_token, refresh_token, user } = resp.data;
        useAuthStore.getState().setAuth(access_token, refresh_token, user);
        processQueue(null, access_token);
        originalRequest.headers.Authorization = `Bearer ${access_token}`;
        return apiClient(originalRequest);
      } catch (refreshErr) {
        processQueue(refreshErr, null);
        useAuthStore.getState().clearAuth();
        useToastStore.getState().push("warning", "Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.");
        return Promise.reject(refreshErr);
      } finally {
        isRefreshing = false;
      }
    }

    if (!originalRequest?._silentError) {
      const errData = error.response?.data?.error;
      const msg =
        errData?.message ||
        (error.code === "ERR_NETWORK"
          ? "Không thể kết nối tới máy chủ EduBot AI."
          : "Đã xảy ra lỗi khi gửi yêu cầu.");
      useToastStore.getState().push("error", msg, errData?.code);
    }

    return Promise.reject(error);
  }
);
