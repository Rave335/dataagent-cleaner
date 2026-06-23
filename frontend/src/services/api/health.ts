import { http, unwrapData } from "@/services/http";
import type { HealthCheck } from "@/types/api";

export function getHealthCheck(): Promise<HealthCheck> {
  return unwrapData(http.get("/health"));
}
