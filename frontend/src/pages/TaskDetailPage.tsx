import { DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Col, Descriptions, Form, Input, Progress, Row, Table, Tag, Timeline, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { QualityRadarChart } from "@/components/charts/QualityRadarChart";
import { JsonBlock } from "@/components/common/JsonBlock";
import { PageIntro } from "@/components/common/PageIntro";
import { TaskStatusTag } from "@/components/common/StatusTag";
import { WorkflowGraph, type WorkflowNodeState } from "@/components/workflow/WorkflowGraph";
import { downloadCleaningOutput } from "@/services/api/cleaning";
import { listDataSources } from "@/services/api/dataSources";
import { getTaskEvents, getTaskLogs, getTaskMonitor, getTaskQuality, rollbackTable } from "@/services/api/monitor";
import type { CleaningTaskRead, CleaningTaskSummary, ExecutionLogRead, RollbackRequest } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime, formatNumber, formatPercent } from "@/utils/format";
import { getWorkflowLabel } from "@/utils/workflow";

const logColumns: ColumnsType<ExecutionLogRead> = [
  { title: "时间", dataIndex: "created_at", key: "created_at", render: (value: string) => formatDateTime(value) },
  { title: "Agent", dataIndex: "agent_name", key: "agent_name" },
  { title: "节点", dataIndex: "node_name", key: "node_name" },
  { title: "耗时(ms)", dataIndex: "duration_ms", key: "duration_ms", render: (value?: number | null) => formatNumber(value) },
  {
    title: "异常",
    dataIndex: "error_message",
    key: "error_message",
    ellipsis: true,
    render: (value?: string | null) => value || "--",
  },
];

type WorkflowHistoryEntry = {
  node?: unknown;
  status?: unknown;
  status_label?: unknown;
  details?: Record<string, unknown> | null;
};

function normalizeWorkflowStatus(status?: string | null): string | undefined {
  const normalized = (status || "").trim().toLowerCase();
  if (!normalized) {
    return undefined;
  }
  if (normalized === "error") {
    return "failed";
  }
  if (normalized === "completed") {
    return "success";
  }
  return normalized;
}

const ACTIVE_TASK_STATUSES = new Set(["pending", "running"]);
const TASK_POLL_INTERVAL = 3_000;

function isActiveTaskStatus(status?: string | null): boolean {
  return ACTIVE_TASK_STATUSES.has((status || "").trim().toLowerCase());
}

function buildWorkflowStates(task: CleaningTaskRead | undefined, logs: ExecutionLogRead[]): Record<string, WorkflowNodeState> {
  const workflowStates: Record<string, WorkflowNodeState> = {};
  const topology = task?.agent_topology as Record<string, unknown> | undefined;
  const nodeHistory = Array.isArray(topology?.node_history) ? (topology.node_history as WorkflowHistoryEntry[]) : [];

  for (const entry of nodeHistory) {
    const key = String(entry.node || "").trim();
    if (!key) {
      continue;
    }
    const details = entry.details || {};
    workflowStates[key] = {
      status: normalizeWorkflowStatus(String(entry.status || "")),
      statusLabel: typeof entry.status_label === "string" ? entry.status_label : undefined,
      durationMs: typeof details.duration_ms === "number" ? details.duration_ms : null,
      hint: details.skipped ? "已跳过" : undefined,
    };
  }

  for (const item of logs) {
    const key = String(item.node_name || item.agent_name || "").trim();
    if (!key) {
      continue;
    }
    workflowStates[key] = {
      ...workflowStates[key],
      status: item.error_message ? "failed" : "success",
      statusLabel: item.error_message ? "失败" : "成功",
      durationMs: item.duration_ms,
      hint: `${item.agent_name} · ${formatDateTime(item.created_at)}`,
    };
  }

  for (const [key, value] of Object.entries(task?.node_states || {})) {
    const current = workflowStates[key];
    workflowStates[key] = {
      ...current,
      status: normalizeWorkflowStatus(value.status) || current?.status,
      statusLabel: value.status_label || current?.statusLabel,
      durationMs: value.duration_ms ?? current?.durationMs ?? null,
      hint: value.hint || current?.hint,
    };
  }

  return workflowStates;
}

export function TaskDetailPage() {
  const { taskId } = useParams<{ taskId: string }>();
  const [rollbackForm] = Form.useForm<RollbackRequest>();
  const [downloading, setDownloading] = useState(false);
  const queryClient = useQueryClient();

  const monitorQuery = useQuery({
    queryKey: ["monitor", "task", taskId],
    queryFn: () => getTaskMonitor(String(taskId)),
    enabled: Boolean(taskId),
    refetchInterval: (query) => (isActiveTaskStatus(query.state.data?.task?.status) ? TASK_POLL_INTERVAL : false),
    refetchIntervalInBackground: true,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
  });
  const isTaskActive = isActiveTaskStatus(monitorQuery.data?.task?.status);
  const qualityQuery = useQuery({
    queryKey: ["monitor", "quality", taskId],
    queryFn: () => getTaskQuality(String(taskId)),
    enabled: Boolean(taskId),
    refetchInterval: isTaskActive ? TASK_POLL_INTERVAL : false,
    refetchIntervalInBackground: true,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
  });
  const logsQuery = useQuery({
    queryKey: ["monitor", "logs", taskId],
    queryFn: () => getTaskLogs(String(taskId)),
    enabled: Boolean(taskId),
    refetchInterval: isTaskActive ? TASK_POLL_INTERVAL : false,
    refetchIntervalInBackground: true,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
  });
  const eventsQuery = useQuery({
    queryKey: ["monitor", "events", taskId],
    queryFn: () => getTaskEvents(String(taskId)),
    enabled: Boolean(taskId),
    refetchInterval: isTaskActive ? TASK_POLL_INTERVAL : false,
    refetchIntervalInBackground: true,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
  });
  const dataSourcesQuery = useQuery({
    queryKey: ["data-sources"],
    queryFn: listDataSources,
  });

  const rollbackMutation = useMutation({
    mutationFn: (payload: RollbackRequest) => rollbackTable(payload),
    onSuccess: () => {
      message.success("回滚请求已提交");
      rollbackForm.resetFields();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    },
  });

  const task = monitorQuery.data?.task;
  const topology = (task?.agent_topology || {}) as Record<string, unknown>;
  const outputPath = typeof topology.output_path === "string" ? topology.output_path : null;
  const outputDataSourceId = typeof topology.output_data_source_id === "string" ? topology.output_data_source_id : null;
  const latestReport = qualityQuery.data?.quality_reports?.[0] || null;
  const logs = logsQuery.data?.logs || [];
  const events = eventsQuery.data?.events || [];
  const dataSources = dataSourcesQuery.data || [];
  const outputDataSource = outputDataSourceId ? dataSources.find((ds) => ds.id === outputDataSourceId) || null : null;
  const workflowStates = useMemo<Record<string, WorkflowNodeState>>(() => buildWorkflowStates(task, logs), [logs, task]);
  const refetchQuality = qualityQuery.refetch;
  const refetchLogs = logsQuery.refetch;
  const refetchEvents = eventsQuery.refetch;

  useEffect(() => {
    if (!task) {
      return;
    }

    queryClient.setQueryData<CleaningTaskSummary[]>(["cleaning", "tasks"], (cachedTasks: CleaningTaskSummary[] | undefined) =>
      cachedTasks?.map((cachedTask: CleaningTaskSummary) =>
        cachedTask.id === task.id
          ? {
              ...cachedTask,
              status: task.status,
              total_rows: task.total_rows,
              cleaned_rows: task.cleaned_rows,
              quality_score: task.quality_score,
              node_states: task.node_states ?? cachedTask.node_states,
            }
          : cachedTask,
      ),
    );

    if (!isTaskActive) {
      void queryClient.invalidateQueries({ queryKey: ["cleaning", "tasks"], refetchType: "active" });
      void Promise.all([refetchQuality(), refetchLogs(), refetchEvents()]);
    }
  }, [isTaskActive, queryClient, refetchEvents, refetchLogs, refetchQuality, task]);

  const chunkCount = Number(topology.chunk_count || 0);
  const chunksCompleted = Number(topology.chunks_completed || 0);
  const chunkPercent = chunkCount > 0 ? Math.round((chunksCompleted / chunkCount) * 100) : 0;

  const handleDownload = useCallback(async () => {
    if (!taskId) {
      return;
    }
    setDownloading(true);
    try {
      const { blob, filename } = await downloadCleaningOutput(taskId);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      message.success(`已下载 ${filename}`);
    } catch (error) {
      message.error(getErrorMessage(error));
    } finally {
      setDownloading(false);
    }
  }, [taskId]);

  if (!taskId) {
    return (
      <div className="page-shell">
        <Alert type="error" showIcon message="缺少任务 ID" />
      </div>
    );
  }

  return (
    <div className="page-shell">
      <PageIntro
        title="任务详情"
        subtitle="展示任务状态、工作流执行进度、质量报告和回滚入口。"
        extra={
          <Button
            icon={<ReloadOutlined />}
            onClick={() => {
              monitorQuery.refetch();
              qualityQuery.refetch();
              logsQuery.refetch();
              eventsQuery.refetch();
            }}
          >
            刷新
          </Button>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={16}>
          <Card bordered={false} title="任务概览">
            <Descriptions column={2} size="small">
              <Descriptions.Item label="任务 ID">{task?.id || taskId}</Descriptions.Item>
              <Descriptions.Item label="状态">
                <TaskStatusTag status={task?.status} label={task?.status_label} />
              </Descriptions.Item>
              <Descriptions.Item label="工作流">{getWorkflowLabel(task?.workflow_name)}</Descriptions.Item>
              <Descriptions.Item label="数据源">{task?.data_source_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="总行数">{formatNumber(task?.total_rows)}</Descriptions.Item>
              <Descriptions.Item label="清洗后行数">{formatNumber(task?.cleaned_rows)}</Descriptions.Item>
              <Descriptions.Item label="异常行数">{formatNumber(task?.error_rows)}</Descriptions.Item>
              <Descriptions.Item label="质量分">{formatPercent(task?.quality_score)}</Descriptions.Item>
              <Descriptions.Item label="开始时间">{formatDateTime(task?.started_at)}</Descriptions.Item>
              <Descriptions.Item label="完成时间">{formatDateTime(task?.finished_at)}</Descriptions.Item>
              <Descriptions.Item label="输出文件">
                {outputPath ? (
                  <Button
                    type="primary"
                    icon={<DownloadOutlined />}
                    onClick={handleDownload}
                    loading={downloading}
                  >
                    下载 {outputPath.split(/[\\/]/).pop()}
                  </Button>
                ) : task?.status === "success" ? (
                  <Typography.Text type="secondary">等待索引同步...</Typography.Text>
                ) : (
                  "--"
                )}
              </Descriptions.Item>
              <Descriptions.Item label="输出数据源">
                {outputDataSource ? (
                  <Link to="/data-sources">
                    <Tag color="green">cleaned:{taskId.slice(0, 8)}</Tag>
                  </Link>
                ) : task?.status === "success" ? (
                  <Typography.Text type="secondary">等待同步...</Typography.Text>
                ) : (
                  "--"
                )}
              </Descriptions.Item>
            </Descriptions>
          </Card>

          {topology.mode === "chunked" ? (
            <Card bordered={false} title="分块处理进度" style={{ marginTop: 16 }}>
              <Progress
                percent={chunkPercent}
                format={() => `${chunksCompleted}/${chunkCount}`}
                status={task?.status === "success" ? "success" : "active"}
              />
            </Card>
          ) : null}

          <WorkflowGraph title="工作流节点执行态" states={workflowStates} />
        </Col>

        <Col xs={24} xl={8}>
          <QualityRadarChart report={latestReport} />
          <Card bordered={false} title="最新质量明细" style={{ marginTop: 16 }}>
            <JsonBlock value={latestReport?.details || { message: "暂无明细" }} minHeight={180} />
          </Card>
        </Col>
      </Row>

      {latestReport?.rollback_recommended ? (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 16 }}
          message="质量报告建议回滚"
          description="如果当前任务已经写入数据湖，可在下方填写表名和快照信息后执行回滚。"
        />
      ) : null}

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={14}>
          <Card bordered={false} title="执行日志">
            <Table<ExecutionLogRead>
              rowKey="id"
              columns={logColumns}
              dataSource={logs}
              pagination={{ pageSize: 8 }}
              size="small"
            />
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Card bordered={false} title="事件流">
            {events.length > 0 ? (
              <Timeline
                items={events.map((event, index) => ({
                  key: `${index}`,
                  children: <Typography.Text>{event}</Typography.Text>,
                }))}
              />
            ) : (
              <Typography.Text type="secondary">Redis 事件流当前为空。</Typography.Text>
            )}
          </Card>
        </Col>
      </Row>

      <Card bordered={false} title="回滚控制" style={{ marginTop: 16 }}>
        <Form<RollbackRequest>
          form={rollbackForm}
          layout="vertical"
          onFinish={(values) => rollbackMutation.mutate(values)}
        >
          <Row gutter={[16, 16]}>
            <Col xs={24} md={8}>
              <Form.Item label="表名" name="table_name" rules={[{ required: true, message: "请输入表名" }]}>
                <Input placeholder="cleaned_customer" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="命名空间" name="namespace" initialValue="default">
                <Input placeholder="default" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="快照 ID" name="snapshot_id">
                <Input placeholder="可选" />
              </Form.Item>
            </Col>
          </Row>
          <Button type="primary" danger htmlType="submit" loading={rollbackMutation.isPending}>
            执行回滚
          </Button>
        </Form>
      </Card>
    </div>
  );
}
