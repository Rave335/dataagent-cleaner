import {
  CheckCircleOutlined,
  InboxOutlined,
  MessageOutlined,
  PlayCircleOutlined,
  RobotOutlined,
  ScanOutlined,
  SendOutlined,
  ThunderboltOutlined,
  DeleteOutlined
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
  message,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Timeline,
  Typography,
  Upload,
} from "antd";
import { useMutation } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { PageIntro } from "@/components/common/PageIntro";
import { RuleConfirmationPanel } from "@/components/cleaning/RuleConfirmationPanel";
import { DiffTable } from "@/components/preview/DiffTable";
import { WorkflowGraph, type WorkflowNodeState } from "@/components/workflow/WorkflowGraph";
import { confirmPreview, ocrPreview, ocrUpload, planCleaning, previewCleaning, previewWithRules, batchUpload } from "@/services/api/cleaning";
import type { OCRPreviewResult } from "@/services/api/cleaning";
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
  { label: "JSON", value: "json" },
  { label: "Markdown (RAG 推荐)", value: "md" },
  { label: "文本 (逐行)", value: "txt" },
];

const WORKFLOW_OPTIONS = [
  { label: "default_clean_flow", value: "default_clean_flow" },
  { label: "ocr_clean_flow (图片OCR清洗)", value: "ocr_clean_flow" },
];

const SANITIZER_OPTIONS = [
  { label: "不脱敏 (保留原始值)", value: "none" },
  { label: "保留后4位 (****1234)", value: "last4" },
  { label: "哈希化 (SHA256)", value: "hash" },
  { label: "令牌化 (可逆)", value: "tokenize" },
  { label: "完全替换 [REDACTED]", value: "redact" },
];

const INITIAL_MESSAGE: CleaningConversationMessage = {
  role: "assistant",
  content:
    "先告诉我你的清洗目标、输出格式和约束条件。你也可以上传样本文件，我会先根据样本生成方案，再进入预览确认。"
};

export function UploadPreviewPage() {
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [messages, setMessages] = useState<CleaningConversationMessage[]>([INITIAL_MESSAGE]);
  const [draft, setDraft] = useState("");
  const [workflowName, setWorkflowName] = useState("default_clean_flow");
  const [outputFormat, setOutputFormat] = useState("parquet");
  const outputFormatRef = useRef(outputFormat);
  outputFormatRef.current = outputFormat;
  const [sanitizerStrategy, setSanitizerStrategy] = useState("none");
  const [planResponse, setPlanResponse] = useState<CleaningPlanResponse | null>(null);
  const [assistantPlan, setAssistantPlan] = useState<CleaningPlan | null>(null);
  const [previewData, setPreviewData] = useState<UploadPreviewRead | null>(null);
  const [confirmedRules, setConfirmedRules] = useState<RuleSuggestion[] | null>(null);
  const [ocrResult, setOCRResult] = useState<OCRPreviewResult | null>(null);
  const [questionResponses, setQuestionResponses] = useState<Record<number, string>>({});
  const navigate = useNavigate();

  const isSingleImage = selectedFiles.length === 1 && /\.(png|jpg|jpeg|tiff|tif|bmp|webp)$/i.test(selectedFiles[0].name);

  const clearState = () => {
    setPlanResponse(null);
    setAssistantPlan(null);
    setPreviewData(null);
    setConfirmedRules(null);
    setOCRResult(null);
    setQuestionResponses({});
  };

  const removeFile = (index: number) => {
    setSelectedFiles((prev) => prev.filter((_, i) => i !== index));
    clearState();
  };

  const planMutation = useMutation({
    mutationFn: planCleaning,
    onSuccess: (payload) => {
      setPlanResponse(payload);
      setAssistantPlan(payload.plan);
      setWorkflowName(payload.plan.workflow_name);
      // 保留用户在 UI 中手动选择的输出格式，不因 LLM 返回的计划而覆盖
      if (payload.plan.sanitizer_strategy) setSanitizerStrategy(payload.plan.sanitizer_strategy);
      setConfirmedRules(null);
      setPreviewData(null);
      setQuestionResponses({});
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

  const ocrPreviewMutation = useMutation({
    mutationFn: (file: File) => ocrPreview(file),
    onSuccess: (payload) => {
      setOCRResult(payload);
      message.success(`OCR 识别完成，共提取 ${payload.row_count} 行文本`);
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const ocrUploadMutation = useMutation({
    mutationFn: (file: File) => {
      console.log("[OCR Upload] outputFormat =", outputFormatRef.current);
      return ocrUpload({ file, workflowName, outputFormat: outputFormatRef.current });
    },
    onSuccess: (payload) => {
      message.success(`OCR 清洗任务已提交，共 ${payload.ocr_row_count} 行`);
      navigate(`/tasks/${payload.task_id}`);
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const batchUploadMutation = useMutation({
    mutationFn: () =>
      batchUpload({ files: selectedFiles, workflowName, outputFormat: outputFormatRef.current }),
    onSuccess: (payload) => {
      message.success(`批量上传完成：${payload.total} 个任务已提交`);
      if (payload.tasks.length === 1) {
        navigate(`/tasks/${payload.tasks[0].task_id}`);
      } else {
        navigate("/tasks");
      }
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

    const hasResponses = Object.values(questionResponses).some((v) => v.trim());
    let userContent = content;
    if (hasResponses) {
      const qaPairs = Object.entries(questionResponses)
        .filter(([_, v]) => v.trim())
        .map(([idx, v]) => `Q${Number(idx) + 1}: ${assistantPlan?.follow_up_questions?.[Number(idx)] || ""}\nA: ${v}`)
        .join("\n\n");
      userContent = content
        ? `${content}\n\n补充确认：\n${qaPairs}`
        : `补充确认：\n${qaPairs}`;
    }

    const nextMessages = [...messages, { role: "user", content: userContent } as CleaningConversationMessage];
    setMessages(nextMessages);
    setDraft("");
    setQuestionResponses({});
    planMutation.mutate({
      files: selectedFiles.length > 0 ? selectedFiles : null,
      userGoal: userContent,
      workflowName,
      outputFormat,
      sanitizerStrategy,
      messages: nextMessages
    });
  };

  const handleConfirmRules = (rules: RuleSuggestion[]) => {
    if (selectedFiles.length === 0) {
      message.error("请先上传待清洗文件");
      return;
    }
    setConfirmedRules(rules);
    previewWithRulesMutation.mutate({
      files: selectedFiles,
      workflowName,
      outputFormat,
      sanitizerStrategy,
      confirmedRules: rules,
    });
  };

  const handlePreview = () => {
    if (selectedFiles.length === 0) {
      message.error("请先上传待清洗文件");
      return;
    }
    if (!assistantPlan) {
      message.error("请先生成清洗方案");
      return;
    }
    previewMutation.mutate({
      files: selectedFiles,
      workflowName,
      outputFormat,
      sanitizerStrategy,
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
                multiple={true}
                fileList={selectedFiles.map((file, idx) => ({
                  uid: `${idx}-${file.name}`,
                  name: file.name,
                  status: "done" as const,
                  originFileObj: file,
                }))}
                beforeUpload={(file) => {
                  setSelectedFiles((prev) => [...prev, file]);
                  clearState();
                  return false;
                }}
                onRemove={(uploadFile) => {
                  const idx = selectedFiles.findIndex(
                    (f) => f.name === uploadFile.name && f.size === uploadFile.size
                  );
                  if (idx !== -1) removeFile(idx);
                }}
              >
                <p className="ant-upload-drag-icon">
                  <InboxOutlined />
                </p>
                <p className="ant-upload-text">上传 CSV / Excel / JSON / Parquet / 图片 (PNG/JPG/TIFF/BMP)</p>
                <p className="ant-upload-hint">支持多文件同时上传。多个同结构文件将自动合并处理。</p>
              </Upload.Dragger>

              {selectedFiles.length > 0 && (
                <List
                  size="small"
                  bordered
                  dataSource={selectedFiles}
                  renderItem={(file, idx) => (
                    <List.Item
                      actions={[
                        <Button
                          key="remove"
                          type="text"
                          size="small"
                          danger
                          icon={<DeleteOutlined />}
                          onClick={() => removeFile(idx)}
                        />
                      ]}
                    >
                      <Typography.Text>{file.name}</Typography.Text>
                      <Typography.Text type="secondary" style={{ marginLeft: 8 }}>
                        ({(file.size / 1024).toFixed(1)} KB)
                      </Typography.Text>
                    </List.Item>
                  )}
                  style={{ marginTop: 8 }}
                />
              )}

              <Row gutter={[12, 12]}>
                <Col xs={24} md={8}>
                  <Typography.Text strong>工作流</Typography.Text>
                  <Select
                    style={{ width: "100%", marginTop: 8 }}
                    value={workflowName}
                    onChange={setWorkflowName}
                    options={WORKFLOW_OPTIONS}
                  />
                </Col>
                <Col xs={24} md={8}>
                  <Typography.Text strong>输出格式</Typography.Text>
                  <Select
                    style={{ width: "100%", marginTop: 8 }}
                    value={outputFormat}
                    onChange={setOutputFormat}
                    options={OUTPUT_FORMAT_OPTIONS}
                  />
                </Col>
                <Col xs={24} md={8}>
                  <Typography.Text strong>脱敏级别</Typography.Text>
                  <Select
                    style={{ width: "100%", marginTop: 8 }}
                    value={sanitizerStrategy}
                    onChange={setSanitizerStrategy}
                    options={SANITIZER_OPTIONS}
                  />
                </Col>
              </Row>

              {isSingleImage ? (
                <Space direction="vertical" size={12} style={{ width: "100%" }}>
                  <Button
                    type="primary"
                    icon={<ScanOutlined />}
                    loading={ocrPreviewMutation.isPending}
                    onClick={() => ocrPreviewMutation.mutate(selectedFiles[0])}
                    block
                  >
                    OCR 预览（先看识别结果再清洗）
                  </Button>
                  <Button
                    icon={<PlayCircleOutlined />}
                    loading={ocrUploadMutation.isPending}
                    onClick={() => ocrUploadMutation.mutate(selectedFiles[0])}
                    block
                  >
                    直接 OCR 清洗（识别后直接进入清洗流水线）
                  </Button>
                  {ocrResult ? (
                    <Card size="small" title={`OCR 预览结果：${ocrResult.file_name}`}>
                      <Descriptions column={2} size="small">
                        <Descriptions.Item label="提取行数">{ocrResult.row_count}</Descriptions.Item>
                        <Descriptions.Item label="字段数">{ocrResult.column_count}</Descriptions.Item>
                      </Descriptions>
                      <div style={{ maxHeight: 260, overflow: "auto", marginTop: 12 }}>
                        <Table
                          rowKey="line_index"
                          dataSource={ocrResult.text_lines.slice(0, 30)}
                          columns={[
                            { title: "#", dataIndex: "line_index", width: 50 },
                            { title: "提取文字", dataIndex: "text", ellipsis: true },
                            {
                              title: "置信度",
                              dataIndex: "confidence",
                              width: 80,
                              render: (v: number) => {
                                const valid = v != null && !Number.isNaN(v) && v >= 0;
                                const color = valid ? (v > 0.8 ? "success" : v > 0.5 ? "warning" : "error") : "default";
                                return (
                                  <Tag color={color}>
                                    {valid ? `${(v * 100).toFixed(0)}%` : "N/A"}
                                  </Tag>
                                );
                              },
                            },
                          ]}
                          size="small"
                          pagination={false}
                        />
                      </div>
                    </Card>
                  ) : null}
                </Space>
              ) : null}

              {selectedFiles.length > 0 && (
                <Button
                  icon={<ThunderboltOutlined />}
                  loading={batchUploadMutation.isPending}
                  onClick={() => batchUploadMutation.mutate()}
                  block
                  style={{ marginTop: 4 }}
                >
                  批量直接清洗（跳过对话，{selectedFiles.length} 个文件直接提交任务）
                </Button>
              )}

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
                  <Descriptions.Item label="工作流">
                    <Select
                      size="small"
                      value={workflowName}
                      onChange={(v) => setWorkflowName(v)}
                      options={WORKFLOW_OPTIONS}
                      style={{ width: 220 }}
                    />
                  </Descriptions.Item>
                  <Descriptions.Item label="输出格式">{assistantPlan.output_format}</Descriptions.Item>
                  <Descriptions.Item label="风险等级">
                    <Tag color={assistantPlan.risk_level === "high" ? "error" : assistantPlan.risk_level === "medium" ? "warning" : "success"}>
                      {{ low: "低", medium: "中", high: "高" }[assistantPlan.risk_level] ?? assistantPlan.risk_level}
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
                  {assistantPlan.follow_up_questions.length > 0 ? (
                    <Space direction="vertical" size={12} style={{ width: "100%" }}>
                      {assistantPlan.follow_up_questions.map((question, idx) => (
                        <div key={idx}>
                          <Typography.Text style={{ display: "block", marginBottom: 4 }}>
                            {idx + 1}. {question}
                          </Typography.Text>
                          <Input.TextArea
                            rows={2}
                            placeholder="输入你的回答或选择..."
                            value={questionResponses[idx] || ""}
                            onChange={(e) =>
                              setQuestionResponses((prev) => ({ ...prev, [idx]: e.target.value }))
                            }
                          />
                        </div>
                      ))}
                    </Space>
                  ) : (
                    <Typography.Text type="secondary">当前方案信息已足够进入预览。</Typography.Text>
                  )}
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
