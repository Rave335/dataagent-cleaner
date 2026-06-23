import { http, unwrapData } from "@/services/http";
import type { DataSourceCreatePayload, DataSourceRead } from "@/types/api";

export function listDataSources(): Promise<DataSourceRead[]> {
  return unwrapData(http.get("/data-sources"));
}

export function createDataSource(payload: DataSourceCreatePayload): Promise<DataSourceRead> {
  return unwrapData(http.post("/data-sources", payload));
}
