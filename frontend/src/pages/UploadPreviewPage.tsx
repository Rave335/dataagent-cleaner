import {
  CheckCircleOutlined,
  InboxOutlined,
  MessageOutlined,
  PlayCircleOutlined,
  RobotOutlined,
  SendOutlined
} from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Input,
  List,
  Row,
  Select,
  Space,
  Statistic,
  Tag,
  Timeline,
  Typography,
  Upload,
  message
} from "antd";
import { useMutation } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { PageIntro } from "@/components/common/PageIntro";
import { RuleConfirmationPanel } from "@/components/cleaning/RuleConfirmationPanel";
import { DiffTable } from "@/components/preview/DiffTable";
import { WorkflowGraph, type WorkflowNodeState } from "@/components/workflow/WorkflowGraph";
import { confirmPreview, planCleaning, previewCleaning, previewWithRules } from "@/services/api/cleaning";
import type {
  CleaningConversationMessage,
  CleaningPlan,
  CleaningPlanResponse,
  RuleSuggestion,
  UploadPreviewRead
} from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatNumber, stringifyValue } from "@/utils/format";

const OUTPUT_FORMAT_OPTIONS = [
  { label: "Parquet", value: "parquet" },
  { label: "CSV", value: "csv" },
  { label: "Excel (.xlsx)", value: "xlsx" },
  { label: "JSON", value: "json" }
];

const WORKFLOW_OPTIONS = [{ label: "default_clean_flow", value: "default_clean_flow" }];

const INITIAL_MESSAGE: CleaningConversationMessage = {
  role: "assistant",
  content:
    "先告诉我你的清洗目标、输出格式和约束条件。你也可以上传样本文件，我会先根据样本生成方案，再进入预览确认。"
};

export function UploadPreviewPage() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [messages, setMessages] = useState<CleaningConversationMessage[]>([INITIAL_MESSAGE]);
  const [draft, setDraft] = useState("");
  const [workflowName, setWorkflowName] = useState("default_clean_flow");
  const [outputFormat, setOutputFormat] = useState("parquet");
  const [planResponse, setPlanResponse] = useState<CleaningPlanResponse | null>(null);
  const [assistantPlan, setAssistantPlan] = useState<CleaningPlan | null>(null);
  const [previewData, setPreviewData] = useState<UploadPreviewRead | null>(null);
  const [confirmedRules, setConfirmedRules] = useState<RuleSuggestion[] | null>(null);
  const navigate = useNavigate();

  const planMutation = useMutation({
    mutationFn: planCleaning,
    onSuccess: (payload) => {
      setPlanResponse(payload);
      setAssistantPlan(payload.plan);
      setWorkflowName(payload.plan.workflow_name);
      setOutputFormat(payload.plan.output_format);
      setConfirmedRules(null);
      setPreviewData(null);
      setMessages((current) => [...current, { role: "assistant", content: payload.assistant_message }]);
      message.success("方案已生成");
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const previewMutation = useMutation({
    mutationFn: previewCleaning,
    onSuccess: (payload) => {
      setPreviewData(payload);
      message.success("预览已生成");
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const previewWithRulesMutation = useMutation({
    mutationFn: previewWithRules,
    onSuccess: (payload) => {
      setPreviewData(payload);
      message.success(`预览已生成，应用了 ${payload.rules_count || 0} 条规则`);
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const confirmMutation = useMutation({
    mutationFn: (previewId: string) => confirmPreview(previewId),
    onSuccess: (payload) => {
      message.success("正式任务已提交");
      navigate(`/tasks/${payload.task_id}`);
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const nodeStates = useMemo<Record<string, WorkflowNodeState>>(() => {
    const history = previewData?.preview_summary?.node_history || [];
    return history.reduce<Record<string, WorkflowNodeState>>((acc, item) => {
      const key = String(item.node_name || item.node || item.agent_name || "").trim();
      if (!key) {
        return acc;
      }
      acc[key] = {
        status: String(item.status || (item.error ? "failed" : "success")),
        hint: typeof item.summary === "string" ? item.summary : undefined
      };
      return acc;
    }, {});
  }, [previewData]);

  const handlePlan = () => {
    const content = draft.trim();
    if (!content) {
      message.error("请输入清洗需求");
      return;
    }

    const nextMessages = [...messages, { role: "user", content } as CleaningConversationMessage];
    setMessages(nextMessages);
    setDraft("");
    planMutation.mutate({
      file: selectedFile,
      userGoal: content,
      workflowName,
      outputFormat,
      messages: nextMessages
    });
  };

  const handleConfirmRules = (rules: RuleSuggestion[]) => {
    if (!selectedFile) {
      message.error("请先上传待清洗文件");
      return;
    }
    setConfirmedRules(rules);
    previewWithRulesMutation.mutate({
      file: selectedFile,
      workflowName,
      outputFormat,
      confirmedRules: rules,
    });
  };

  const handlePreview = () => {
    if (!selectedFile) {
      message.error("请先上传待清洗文件");
      return;
    }
    if (!assistantPlan) {
      message.error("请先生成清洗方案");
      return;
    }
    previewMutation.mutate({
      file: selectedFile,
      workflowName,
      outputFormat,
      assistantPlan
    });
  };

  return (
    <div className="page-shell">
      <PageIntro
        title="对话式清洗助手"
        subtitle="先和模型确认需求，再进入样本预览和正式清洗。"
      />

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="当前模式"
        description="这是“智能体协商 -> 方案确认 -> 预览验证 -> 正式清洗”的闭环，输出格式和清洗方案都可在对话中确认。"
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={10}>
          <Card bordered={false} title="1. 和清洗助手对话">
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Upload.Dragger
                multiple={false}
                maxCount={1}
                beforeUpload={(file) => {
                  setSelectedFile(file);
                  setPlanResponse(null);
                  setAssistantPlan(null);
                  setPreviewData(null);
                  return false;
                }}
                onRemove={() => {
                  setSelectedFile(null);
                  setPlanResponse(null);
                  setAssistantPlan(null);
                  setPreviewData(null);
                }}
              >
                <p className="ant-upload-drag-icon">
                  <InboxOutlined />
                </p>
                <p className="ant-upload-text">上传 CSV / Excel / JSON / Parquet，助手会先分析样本</p>
                <p className="ant-upload-hint">不上传文件也能先确认方案，再补样本进入预览。</p>
              </Upload.Dragger>

              <Row gutter={[12, 12]}>
                <Col xs={24} md={12}>
                  <Typography.Text strong>工作流</Typography.Text>
                  <Select
                    style={{ width: "100%", marginTop: 8 }}
                    value={workflowName}
                    onChange={setWorkflowName}
                    options={WORKFLOW_OPTIONS}
                  />
                </Col>
                <Col xs={24} md={12}>
                  <Typography.Text strong>输出格式</Typography.Text>
                  <Select
                    style={{ width: "100%", marginTop: 8 }}
                    value={outputFormat}
                    onChange={setOutputFormat}
                    options={OUTPUT_FORMAT_OPTIONS}
                  />
                </Col>
              </Row>

              <div className="chat-thread">
                {messages.map((item, index) => (
                  <div key={`${item.role}-${index}`} className={`chat-item chat-item-${item.role}`}>
                    <div className={`chat-bubble chat-bubble-${item.role}`}>
                      <Space align="start">
                        {item.role === "assistant" ? <RobotOutlined /> : <MessageOutlined />}
                        <Typography.Text>{item.content}</Typography.Text>
                      </Space>
                    </div>
                  </div>
                ))}
              </div>

              <Input.TextArea
                rows={5}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="例如：这是一批客户数据，手机号和邮箱有缺失，最终要导出成 CSV 给业务同事复核。"
              />

              <Button
                type="primary"
                icon={<SendOutlined />}
                loading={planMutation.isPending}
                onClick={handlePlan}
              >
                生成 / 更新方案
              </Button>
            </Space>
          </Card>
        </Col>

        <Col xs={24} xl={14}>
          {assistantPlan ? (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card bordered={false} title="2. 助手生成的清洗方案">
                <Descriptions column={2} size="small">
                  <Descriptions.Item label="工作流">{assistantPlan.workflow_name}</Descriptions.Item>
                  <Descriptions.Item label="输出格式">{assistantPlan.output_format}</Descriptions.Item>
                  <Descriptions.Item label="风险等级">
                    <Tag color={assistantPlan.risk_level === "high" ? "error" : assistantPlan.risk_level === "medium" ? "warning" : "success"}>
                      {assistantPlan.risk_level}
                    </Tag>
                  </Descriptions.Item>
                  <Descriptions.Item label="语义修复">
                    {assistantPlan.enable_semantic_repair ? "建议启用" : "当前不启用"}
                  </Descriptions.Item>
                  <Descriptions.Item label="数据源类型">{assistantPlan.source_type || "--"}</Descriptions.Item>
                  <Descriptions.Item label="需确认">
                    {assistantPlan.requires_confirmation ? "是" : "否"}
                  </Descriptions.Item>
                </Descriptions>

                <div className="plan-section">
                  <Typography.Text strong>清洗目标</Typography.Text>
                  <div className="tag-list">
                    {assistantPlan.cleaning_goals.map((item) => (
                      <Tag key={item} color="blue">
                        {item}
                      </Tag>
                    ))}
                  </div>
                </div>

                <div className="plan-section">
                  <Typography.Text strong>质量检查</Typography.Text>
                  <List
                    size="small"
                    dataSource={assistantPlan.quality_checks}
                    renderItem={(item) => <List.Item>{item}</List.Item>}
                  />
                </div>

                <div className="plan-section">
                  <Typography.Text strong>规则建议</Typography.Text>
                  {assistantPlan.rule_suggestions.length > 0 ? (
                    <RuleConfirmationPanel
                      suggestions={assistantPlan.rule_suggestions}
                      columns={planResponse?.columns || assistantPlan.target_columns || []}
                      onConfirm={handleConfirmRules}
                      loading={previewWithRulesMutation.isPending}
                    />
                  ) : (
                    <Typography.Text type="secondary">当前没有额外规则建议，可直接生成预览。</Typography.Text>
                  )}
                </div>

                <div className="plan-section">
                  <Typography.Text strong>样本观察</Typography.Text>
                  <List
                    size="small"
                    dataSource={assistantPlan.sample_observations}
                    locale={{ emptyText: "尚未上传文件样本。" }}
                    renderItem={(item) => <List.Item>{item}</List.Item>}
                  />
                </div>

                <div className="plan-section">
                  <Typography.Text strong>待确认问题</Typography.Text>
                  <List
                    size="small"
                    dataSource={assistantPlan.follow_up_questions}
                    locale={{ emptyText: "当前方案信息已足够进入预览。" }}
                    renderItem={(item) => <List.Item>{item}</List.Item>}
                  />
                </div>

                {planResponse?.knowledge_context ? (
                  <Alert
                    style={{ marginTop: 16 }}
                    type="info"
                    showIcon
                    message="知识检索补充"
                    description={planResponse.knowledge_context}
                  />
                ) : null}

                {assistantPlan.rule_suggestions.length > 0 && !confirmedRules ? (
                  <Alert
                    style={{ marginTop: 12 }}
                    type="info"
                    showIcon
                    message="建议先在上方确认/调整规则，确认后会自动生成预览。也可以直接点下方按钮跳过规则确认。"
                  />
                ) : null}
                <Button
                  type={confirmedRules ? "default" : "primary"}
                  icon={<PlayCircleOutlined />}
                  style={{ marginTop: 16 }}
                  loading={previewMutation.isPending}
                  onClick={handlePreview}
                >
                  {confirmedRules
                    ? "跳过规则使用默认配置生成预览"
                    : "按当前方案生成预览"}
                </Button>
              </Card>

              <WorkflowGraph title="计划对应的工作流" states={nodeStates} />
            </Space>
          ) : (
            <Card bordered={false}>
              <Empty
                description="先在左侧输入清洗需求，助手会先生成方案。"
                image={Empty.PRESENTED_IMAGE_SIMPLE}
              />
            </Card>
          )}
        </Col>
      </Row>

      {previewData ? (
        <Space direction="vertical" size={16} style={{ width: "100%", marginTop: 16 }}>
          <Card bordered={false} title="3. 样本预览与执行影响">
            <Row gutter={[16, 16]}>
              <Col xs={24} md={6}>
                <Card bordered={false} className="preview-metric-card">
                  <Statistic title="总行数" value={formatNumber(previewData.total_rows || 0)} />
                </Card>
              </Col>
              <Col xs={24} md={6}>
                <Card bordered={false} className="preview-metric-card">
                  <Statistic title="字段数" value={formatNumber(previewData.columns.length)} />
                </Card>
              </Col>
              <Col xs={24} md={6}>
                <Card bordered={false} className="preview-metric-card">
                  <Statistic title="输出格式" value={previewData.output_format} />
                </Card>
              </Col>
              <Col xs={24} md={6}>
                <Card bordered={false} className="preview-metric-card">
                  <Statistic title="执行引擎" value={String(previewData.preview_summary.execution_engine || "pandas")} />
                </Card>
              </Col>
            </Row>

            <Alert
              style={{ marginTop: 16 }}
              type="info"
              showIcon
              message={`预览文件：${previewData.file_name}`}
              description={
                <>
                  <div>输入路径：{previewData.input_path}</div>
                  <div>预计输出路径：{previewData.estimated_output_path || "后端未返回"}</div>
                </>
              }
            />
          </Card>

          <DiffTable
            beforeRows={previewData.sample_rows}
            afterRows={Array.isArray(previewData.preview_summary.sample_output) ? previewData.preview_summary.sample_output : undefined}
          />

          <Card bordered={false} title="节点执行摘要">
            {(previewData.preview_summary.node_history || []).length > 0 ? (
              <Timeline
                items={(previewData.preview_summary.node_history || []).map((item, index) => ({
                  key: `${index}`,
                  children: (
                    <Space direction="vertical" size={4}>
                      <Typography.Text strong>
                        {String(item.node_name || item.node || item.agent_name || `node-${index}`)}
                      </Typography.Text>
                      <Typography.Text type="secondary">{stringifyValue(item)}</Typography.Text>
                    </Space>
                  )
                }))}
              />
            ) : (
              <Typography.Text type="secondary">当前预览没有返回节点历史。</Typography.Text>
            )}
          </Card>

          {(previewData.preview_summary.errors || []).length > 0 ? (
            <Alert
              type="warning"
              showIcon
              message="预览阶段发现问题"
              description={(previewData.preview_summary.errors || []).join("，")}
            />
          ) : null}

          <Button
            type="primary"
            size="large"
            icon={<CheckCircleOutlined />}
            loading={confirmMutation.isPending}
            onClick={() => confirmMutation.mutate(previewData.preview_id)}
          >
            确认并提交正式清洗任务
          </Button>
        </Space>
      ) : null}
    </div>
  );
}
