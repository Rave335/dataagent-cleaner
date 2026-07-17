import { CheckCircleOutlined, PauseCircleOutlined } from "@ant-design/icons";
import Editor from "@monaco-editor/react";
import { Button, Card, Col, Form, Input, Row, Select, Space, Table, Tabs, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { parse } from "yaml";

import { JsonBlock } from "@/components/common/JsonBlock";
import { PageIntro } from "@/components/common/PageIntro";
import { RULE_TEMPLATES } from "@/constants/ruleTemplates";
import { activateRuleVersion, createRuleVersion, deactivateRuleVersion, importRuleYaml, listRules, previewRule } from "@/services/api/rules";
import type { RuleVersionRead } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime } from "@/utils/format";

const initialDefinition = `target_columns:
  - mobile
pattern: "[^0-9]"
replacement: ""`;

const initialImportYaml = RULE_TEMPLATES[0]?.yaml || "";

function parseYamlObject(content: string): Record<string, unknown> {
  const parsed = parse(content);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("YAML 内容必须解析为对象");
  }
  return parsed as Record<string, unknown>;
}

interface RuleFormValues {
  rule_name: string;
  rule_type: string;
  source: string;
}

export function RulesPage() {
  const queryClient = useQueryClient();
  const [definitionYaml, setDefinitionYaml] = useState(initialDefinition);
  const [importYaml, setImportYaml] = useState(initialImportYaml);
  const [previewValue, setPreviewValue] = useState<Record<string, unknown> | null>(null);
  const [selectedRuleName, setSelectedRuleName] = useState<string>();
  const [form] = Form.useForm<RuleFormValues>();

  const rulesQuery = useQuery({
    queryKey: ["rules"],
    queryFn: listRules,
    staleTime: 30_000,
    placeholderData: []
  });

  const refreshRules = () => queryClient.invalidateQueries({ queryKey: ["rules"] });

  const createMutation = useMutation({
    mutationFn: (payload: RuleFormValues) =>
      createRuleVersion({
        rule_name: payload.rule_name,
        rule_type: payload.rule_type,
        source: payload.source,
        definition: parseYamlObject(definitionYaml)
      }),
    onSuccess: () => {
      message.success("规则版本创建成功");
      refreshRules();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const previewMutation = useMutation({
    mutationFn: () => previewRule(parseYamlObject(definitionYaml)),
    onSuccess: (payload) => {
      setPreviewValue(payload);
      message.success("规则预览通过");
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const importMutation = useMutation({
    mutationFn: (content: string) => importRuleYaml(content),
    onSuccess: () => {
      message.success("YAML 规则导入成功");
      refreshRules();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const activateMutation = useMutation({
    mutationFn: (ruleId: string) => activateRuleVersion(ruleId),
    onSuccess: () => {
      message.success("规则已启用");
      refreshRules();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const deactivateMutation = useMutation({
    mutationFn: (ruleId: string) => deactivateRuleVersion(ruleId),
    onSuccess: () => {
      message.success("规则已停用");
      refreshRules();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const rules = rulesQuery.data || [];
  const filteredRules = useMemo(
    () => (selectedRuleName ? rules.filter((item) => item.rule_name === selectedRuleName) : rules),
    [rules, selectedRuleName]
  );

  const columns: ColumnsType<RuleVersionRead> = [
    { title: "规则名", dataIndex: "rule_name", key: "rule_name" },
    { title: "类型", dataIndex: "rule_type", key: "rule_type" },
    { title: "版本", dataIndex: "version", key: "version" },
    { title: "来源", dataIndex: "source", key: "source" },
    {
      title: "状态",
      dataIndex: "is_active",
      key: "is_active",
      render: (value: boolean) => (value ? "启用中" : "已停用")
    },
    { title: "创建时间", dataIndex: "created_at", key: "created_at", render: (value: string) => formatDateTime(value) },
    {
      title: "操作",
      key: "actions",
      render: (_value, record) =>
        record.is_active ? (
          <Button
            size="small"
            icon={<PauseCircleOutlined />}
            onClick={() => deactivateMutation.mutate(record.id)}
            loading={deactivateMutation.isPending}
          >
            停用
          </Button>
        ) : (
          <Button
            size="small"
            type="primary"
            icon={<CheckCircleOutlined />}
            onClick={() => activateMutation.mutate(record.id)}
            loading={activateMutation.isPending}
          >
            启用
          </Button>
        )
    }
  ];

  return (
    <div className="page-shell">
      <PageIntro title="规则管理" subtitle="维护版本化 YAML 规则，支持预览、导入、启停和历史查询。" />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={14}>
          <Card bordered={false} title="规则版本列表">
            <Space wrap style={{ marginBottom: 16 }}>
              <Select
                allowClear
                placeholder="按规则名过滤"
                value={selectedRuleName}
                onChange={(value) => setSelectedRuleName(value)}
                style={{ width: 220 }}
                options={Array.from(new Set(rules.map((item) => item.rule_name))).map((name) => ({
                  label: name,
                  value: name
                }))}
              />
            </Space>
            <Table<RuleVersionRead>
              rowKey="id"
              loading={rulesQuery.isFetching && !rulesQuery.data}
              columns={columns}
              dataSource={filteredRules}
              pagination={{ pageSize: 8 }}
            />
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Tabs
            items={[
              {
                key: "create",
                label: "新增版本",
                children: (
                  <Card bordered={false}>
                    <Form<RuleFormValues>
                      form={form}
                      layout="vertical"
                      initialValues={{ rule_name: "normalize_phone", rule_type: "regex_replace", source: "manual" }}
                      onFinish={(values) => createMutation.mutate(values)}
                    >
                      <Form.Item label="规则名" name="rule_name" rules={[{ required: true, message: "请输入规则名" }]}>
                        <Input />
                      </Form.Item>
                      <Form.Item label="规则类型" name="rule_type" rules={[{ required: true, message: "请输入规则类型" }]}>
                        <Input />
                      </Form.Item>
                      <Form.Item label="来源" name="source" rules={[{ required: true, message: "请输入来源" }]}>
                        <Select options={[{ label: "manual", value: "manual" }, { label: "yaml", value: "yaml" }, { label: "market", value: "market" }]} />
                      </Form.Item>
                      <Typography.Text strong>Definition YAML</Typography.Text>
                      <div className="editor-shell">
                        <Editor
                          height="260px"
                          defaultLanguage="yaml"
                          value={definitionYaml}
                          onChange={(value) => setDefinitionYaml(value || "")}
                          options={{ minimap: { enabled: false }, fontSize: 13 }}
                        />
                      </div>
                      <Space style={{ marginTop: 16 }}>
                        <Button onClick={() => previewMutation.mutate()} loading={previewMutation.isPending}>
                          预览规则
                        </Button>
                        <Button type="primary" htmlType="submit" loading={createMutation.isPending}>
                          创建版本
                        </Button>
                      </Space>
                    </Form>
                    {previewValue ? (
                      <div style={{ marginTop: 16 }}>
                        <Typography.Text strong>预览结果</Typography.Text>
                        <JsonBlock value={previewValue} />
                      </div>
                    ) : null}
                  </Card>
                )
              },
              {
                key: "import",
                label: "YAML 导入",
                children: (
                  <Card bordered={false}>
                    <Typography.Paragraph type="secondary">
                      导入内容可包含 `rule_name / rule_type / definition` 完整结构。
                    </Typography.Paragraph>
                    <div className="editor-shell">
                      <Editor
                        height="320px"
                        defaultLanguage="yaml"
                        value={importYaml}
                        onChange={(value) => setImportYaml(value || "")}
                        options={{ minimap: { enabled: false }, fontSize: 13 }}
                      />
                    </div>
                    <Button
                      type="primary"
                      style={{ marginTop: 16 }}
                      loading={importMutation.isPending}
                      onClick={() => importMutation.mutate(importYaml)}
                    >
                      导入规则
                    </Button>
                  </Card>
                )
              }
            ]}
          />
        </Col>
      </Row>
    </div>
  );
}
