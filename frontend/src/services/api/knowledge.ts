import { http, unwrapData } from "@/services/http";
import type { FieldLineage, GraphNodeItem, KnowledgeSearchResult } from "@/types/api";

export function searchKnowledge(query: string, limit = 5): Promise<KnowledgeSearchResult> {
  return unwrapData(http.get("/knowledge/search", { params: { q: query, limit } }));
}

export function listGraphFields(keyword = "", limit = 20): Promise<GraphNodeItem[]> {
  return unwrapData(http.get("/knowledge/graph/fields", { params: { keyword, limit } }));
}

export function listGraphRules(keyword = "", limit = 20): Promise<GraphNodeItem[]> {
  return unwrapData(http.get("/knowledge/graph/rules", { params: { keyword, limit } }));
}

export function listGraphCases(keyword = "", limit = 20): Promise<GraphNodeItem[]> {
  return unwrapData(http.get("/knowledge/graph/cases", { params: { keyword, limit } }));
}

export function getFieldLineage(fieldId: string): Promise<FieldLineage[]> {
  return unwrapData(http.get(`/knowledge/graph/lineage/${fieldId}`));
}
