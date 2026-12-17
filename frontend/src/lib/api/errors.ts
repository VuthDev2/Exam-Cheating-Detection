import { ApiError } from "@/lib/api";

export function getApiErrorMessage(error: unknown, fallback?: string) {
  if (error instanceof ApiError) {
    if (error.status === 0) {
      return "Cannot reach the server. Check your connection and try again.";
    }
    if (error.status === 401) {
      return "Your session expired. Sign in again.";
    }
    if (error.status === 403) {
      return "You do not have permission to perform this action.";
    }
    if (error.status >= 500) {
      return "The server could not complete the request. Try again later.";
    }
    return error.message;
  }
  return fallback ?? "Unable to complete the request.";
}
