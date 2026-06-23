import { http, unwrapData } from "@/services/http";
import type { RuleActivationResult, RuleVersionCreatePayload, RuleVersionRead } from "@/types/api";

export function listRules(): Promise<RuleVersionRead[]> {
  return unwrapData(http.get("/rules"));
}

export function getRuleVersions(ruleName: string): Promise<RuleVersionRead[]> {
  return unwrapData(http.get(`/rules/${ruleName}`));
}

export function createRuleVersion(payload: RuleVersionCreatePayload): Promise<RuleVersionRead> {
  return unwrapData(http.post("/rules", payload));
}

export function previewRule(ruleDefinition: Record<string, unknown>): Promise<Record<string, unknown>> {
  return unwrapData(http.post("/rules/preview", ruleDefinition));
}

export function importRuleYaml(content: string): Promise<RuleVersionRead> {
  return unwrapData(
    http.post("/rules/import", {
      content
    })
  );
}

export function activateRuleVersion(ruleId: string): Promise<RuleActivationResult> {
  return unwrapData(http.post(`/rules/${ruleId}/activate`));
}

export function deactivateRuleVersion(ruleId: string): Promise<RuleActivationResult> {
  return unwrapData(http.post(`/rules/${ruleId}/deactivate`));
}
