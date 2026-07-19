import { useState } from "react";
import {
  Button,
  Card,
  Collapse,
  Input,
  Select,
  Space,
  Switch,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import {
  CheckOutlined,
  EditOutlined,
  InfoCircleOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import type { RuleSuggestion } from "@/types/api";

const { Text, Paragraph } = Typography;

const ACTION_LABELS: Record<string, string> = {
  remove_duplicates: "去重",
  fill_null: "空值填充",
  trim_whitespace: "去除空白",
  standardize_date: "日期标准化",
  normalize_phone: "手机号标准化",
  mask_pii: "脱敏处理",
  validate_regex: "正则校验",
  cast_type: "类型转换",
  drop_rows: "删除行",
};

const ACTION_COLORS: Record<string, string> = {
  remove_duplicates: "orange",
  fill_null: "volcano",
  trim_whitespace: "cyan",
  standardize_date: "blue",
  normalize_phone: "green",
  mask_pii: "red",
  validate_regex: "purple",
  cast_type: "geekblue",
  drop_rows: "magenta",
};

interface RuleConfirmationPanelProps {
  suggestions: RuleSuggestion[];
  columns: string[];
  onConfirm: (rules: RuleSuggestion[]) => void;
  loading: boolean;
}

export function RuleConfirmationPanel({
  suggestions,
  columns,
  onConfirm,
  loading,
}: RuleConfirmationPanelProps) {
  const [rules, setRules] = useState<RuleSuggestion[]>(() =>
    suggestions.map((s) => ({ ...s, enabled: s.enabled !== false }))
  );
  const [editingRuleIdx, setEditingRuleIdx] = useState<number | null>(null);

  if (!suggestions || suggestions.length === 0) return null;

  const enabledCount = rules.filter((r) => r.enabled).length;

  const toggleRule = (idx: number) => {
    setRules((prev) =>
      prev.map((r, i) => (i === idx ? { ...r, enabled: !r.enabled } : r))
    );
  };

  const updateParam = (idx: number, key: string, value: unknown) => {
    setRules((prev) =>
      prev.map((r, i) =>
        i === idx
          ? { ...r, params_template: { ...r.params_template, [key]: value } }
          : r
      )
    );
  };

  const toggleAll = (enabled: boolean) => {
    setRules((prev) => prev.map((r) => ({ ...r, enabled })));
  };

  const handleConfirm = () => {
    const enabledRules = rules.filter((r) => r.enabled);
    if (enabledRules.length === 0) {
      message.warning("请至少启用一条规则。");
      return;
    }
    onConfirm(enabledRules);
  };

  const renderParamEditor = (rule: RuleSuggestion, idx: number) => {
    const params = rule.params_template || {};
    const isEditing = editingRuleIdx === idx;

    if (!isEditing) {
      const paramEntries = Object.entries(params).filter(
        ([, v]) => v !== "" && v !== null && (!Array.isArray(v) || v.length > 0)
      );
      if (paramEntries.length === 0) return <Text type="secondary">无参数</Text>;
      return (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
          {paramEntries.map(([k, v]) => (
            <Tag key={k}>
              {k}: {Array.isArray(v) ? (v as string[]).join(", ") : String(v)}
            </Tag>
          ))}
          <Button
            type="link"
            size="small"
            icon={<EditOutlined />}
            onClick={() => setEditingRuleIdx(idx)}
          >
            编辑
          </Button>
        </div>
      );
    }

    return (
      <Space direction="vertical" style={{ width: "100%" }}>
        {rule.rule_type === "remove_duplicates" && (
          <>
            <div>
              <Text type="secondary">去重列:</Text>
              <Select
                mode="multiple"
                style={{ width: "100%" }}
                value={(params.subset as string[]) || params.columns || []}
                onChange={(v) => updateParam(idx, "subset", v)}
                options={columns.map((c) => ({ label: c, value: c }))}
              />
            </div>
            <div>
              <Text type="secondary">保留策略:</Text>
              <Select
                style={{ width: "100%" }}
                value={(params.keep as string) || "first"}
                onChange={(v) => updateParam(idx, "keep", v)}
                options={[
                  { label: "保留第一条", value: "first" },
                  { label: "保留最后一条", value: "last" },
                  { label: "不保留重复", value: "false" },
                ]}
              />
            </div>
          </>
        )}
        {(rule.rule_type === "fill_null" || rule.rule_type === "fillna") && (
          <>
            <div>
              <Text type="secondary">目标列:</Text>
              <Select
                mode="multiple"
                style={{ width: "100%" }}
                value={(params.columns as string[]) || []}
                onChange={(v) => updateParam(idx, "columns", v)}
                options={columns.map((c) => ({ label: c, value: c }))}
              />
            </div>
            <div>
              <Text type="secondary">填充值:</Text>
              <Input
                value={(params.value as string) || ""}
                onChange={(e) => updateParam(idx, "value", e.target.value)}
                placeholder="留空则填充空字符串"
              />
            </div>
          </>
        )}
        {(rule.rule_type === "standardize_date" ||
          rule.rule_type === "datetime_format") && (
          <>
            <div>
              <Text type="secondary">日期列:</Text>
              <Select
                mode="multiple"
                style={{ width: "100%" }}
                value={(params.columns as string[]) || []}
                onChange={(v) => updateParam(idx, "columns", v)}
                options={columns.map((c) => ({ label: c, value: c }))}
              />
            </div>
            <div>
              <Text type="secondary">输出格式:</Text>
              <Select
                style={{ width: "100%" }}
                value={(params.format as string) || "%Y-%m-%d"}
                onChange={(v) => updateParam(idx, "format", v)}
                options={[
                  { label: "YYYY-MM-DD", value: "%Y-%m-%d" },
                  { label: "YYYY/MM/DD", value: "%Y/%m/%d" },
                  { label: "DD/MM/YYYY", value: "%d/%m/%Y" },
                  { label: "YYYY年MM月DD日", value: "%Y年%m月%d日" },
                ]}
              />
            </div>
          </>
        )}
        {(rule.rule_type === "mask_pii" || rule.rule_type === "hash") && (
          <>
            <div>
              <Text type="secondary">脱敏列:</Text>
              <Select
                mode="multiple"
                style={{ width: "100%" }}
                value={(params.columns as string[]) || []}
                onChange={(v) => updateParam(idx, "columns", v)}
                options={columns.map((c) => ({ label: c, value: c }))}
              />
            </div>
            <div>
              <Text type="secondary">脱敏方法:</Text>
              <Select
                style={{ width: "100%" }}
                value={(params.method as string) || "hash"}
                onChange={(v) => updateParam(idx, "method", v)}
                options={[
                  { label: "哈希(SHA256)", value: "hash" },
                  { label: "保留后4位", value: "last4" },
                ]}
              />
            </div>
          </>
        )}
        {(rule.rule_type === "normalize_phone" ||
          rule.rule_type === "phone_normalize") && (
          <>
            <div>
              <Text type="secondary">手机号列:</Text>
              <Input
                value={(params.column as string) || ((params.columns as string[] | undefined)?.[0] ?? "")}
                onChange={(e) => updateParam(idx, "column", e.target.value)}
              />
            </div>
            <div>
              <Text type="secondary">国家码:</Text>
              <Input
                value={(params.country_code as string) || "+86"}
                onChange={(e) => updateParam(idx, "country_code", e.target.value)}
              />
            </div>
          </>
        )}
        {rule.rule_type === "trim_whitespace" && (
          <div>
            <Text type="secondary">目标列:</Text>
            <Select
              mode="multiple"
              style={{ width: "100%" }}
              value={(params.columns as string[]) || []}
              onChange={(v) => updateParam(idx, "columns", v)}
              options={columns.map((c) => ({ label: c, value: c }))}
            />
          </div>
        )}
        <Button
          size="small"
          type="primary"
          ghost
          onClick={() => setEditingRuleIdx(null)}
        >
          完成编辑
        </Button>
      </Space>
    );
  };

  return (
    <Card
      title={
        <Space>
          <ThunderboltOutlined style={{ color: "#2563eb" }} />
          <span>清洗规则确认</span>
          <Tag color={enabledCount > 0 ? "blue" : "default"}>
            {enabledCount}/{rules.length} 启用
          </Tag>
        </Space>
      }
      style={{ marginBottom: 16 }}
      extra={
        <Space>
          <Button size="small" onClick={() => toggleAll(true)}>
            全部启用
          </Button>
          <Button size="small" onClick={() => toggleAll(false)}>
            全部禁用
          </Button>
        </Space>
      }
    >
      <Space direction="vertical" style={{ width: "100%" }} size="middle">
        {rules.map((rule, idx) => (
          <Card
            key={rule.rule_name || idx}
            size="small"
            style={{
              borderColor: rule.enabled ? "#2563eb" : "#d9d9d9",
              opacity: rule.enabled ? 1 : 0.6,
            }}
            title={
              <Space>
                <Switch
                  checked={rule.enabled}
                  onChange={() => toggleRule(idx)}
                  size="small"
                />
                <Text strong={rule.enabled}>{rule.rule_name}</Text>
                <Tag color={ACTION_COLORS[rule.rule_type] || "default"}>
                  {ACTION_LABELS[rule.rule_type] || rule.rule_type}
                </Tag>
              </Space>
            }
            extra={
              rule.reason ? (
                <Tooltip title={rule.reason}>
                  <InfoCircleOutlined style={{ color: "#999" }} />
                </Tooltip>
              ) : null
            }
          >
            {rule.reason && (
              <Paragraph type="secondary" style={{ marginBottom: 8, fontSize: 13 }}>
                {rule.reason}
              </Paragraph>
            )}
            <Collapse
              ghost
              size="small"
              items={[
                {
                  key: "params",
                  label: "规则参数",
                  children: renderParamEditor(rule, idx),
                },
              ]}
            />
          </Card>
        ))}
        <div style={{ textAlign: "right" }}>
          <Button
            type="primary"
            icon={<CheckOutlined />}
            onClick={handleConfirm}
            loading={loading}
            size="large"
          >
            确认规则并生成预览
          </Button>
        </div>
      </Space>
    </Card>
  );
}
