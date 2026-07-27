import { DeleteOutlined, EyeOutlined } from "@ant-design/icons";
import { Button, Card, Col, Input, Popconfirm, Progress, Row, Select, Space, Table, Tag, Tooltip, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { MetricCard } from "@/components/common/MetricCard";
import { PageIntro } from "@/components/common/PageIntro";
import { TaskStatusTag } from "@/components/common/StatusTag";
import { DEFAULT_WORKFLOW_NODES } from "@/constants/workflow";
import { deleteCleaningTask, listCleaningTasks } from "@/services/api/cleaning";
import type { CleaningTaskSummary } from "@/types/api";
import { formatDateTime, formatNumber, formatPercent, getTaskStatusMeta } from "@/utils/format";
import { getWorkflowLabel, getWorkflowSearchText } from "@/utils/workflow";

const NODE_LABELS: Record<string, string> = {
  profiler: "画像Agent",
  rule_caller: "规则Agent",
  semantic_caller: "语义Agent",
  sanitizer: "清洗Agent",
  validator: "校验Agent",
  evolver: "演化Agent",
};

const NODE_TITLES = Object.fromEntries(DEFAULT_WORKFLOW_NODES.map((item) => [item.key, item.title]));

const STATUS_COLOR: Record<string, string> = {
  success: "green",
  running: "blue",
  failed: "red",
  error: "red",
  skipped: "default",
};

const COMPLETED_NODE_STATUSES = new Set(["success", "completed", "skipped"]);
const FAILED_NODE_STATUSES = new Set(["failed", "error"]);
const ACTIVE_TASK_STATUSES = new Set(["pending", "running"]);

type ProgressStatus = "normal" | "active" | "exception" | "success";

function normalizeStatus(status?: string | null): string {
  return (status || "").trim().toLowerCase();
}

function isActiveTaskStatus(status?: string | null): boolean {
  return ACTIVE_TASK_STATUSES.has(normalizeStatus(status));
}

function getNodeLabel(nodeKey: string): string {
  return NODE_LABELS[nodeKey] || NODE_TITLES[nodeKey] || nodeKey;
}

function resolveStageKeys(record: CleaningTaskSummary): string[] {
  const states = record.node_states || {};
  return DEFAULT_WORKFLOW_NODES
    .filter((item) => !item.optional || Boolean(states[item.key]))
    .map((item) => item.key);
}

function getStageProgress(record: CleaningTaskSummary): { percent: number; status: ProgressStatus; detail: string } {
  const taskStatus = normalizeStatus(record.status);
  const states = record.node_states || {};
  const stageKeys = resolveStageKeys(record);
  const totalStages = Math.max(stageKeys.length, 1);
  const stagePercent = 100 / totalStages;

  if (taskStatus === "success") {
    return {
      percent: 100,
      status: "success",
      detail: `${totalStages}/${totalStages} 阶段完成`,
    };
  }

  let completedStages = 0;
  let runningStageKey: string | null = null;
  let failedStageKey: string | null = null;

  for (const stageKey of stageKeys) {
    const stageStatus = normalizeStatus(states[stageKey]?.status);
    if (COMPLETED_NODE_STATUSES.has(stageStatus)) {
      completedStages += 1;
      continue;
    }
    if (!runningStageKey && stageStatus === "running") {
      runningStageKey = stageKey;
      continue;
    }
    if (!failedStageKey && FAILED_NODE_STATUSES.has(stageStatus)) {
      failedStageKey = stageKey;
    }
  }

  let percent = Math.round(completedStages * stagePercent);
  let status: ProgressStatus = "normal";
  let detail = completedStages > 0 ? `${completedStages}/${totalStages} 阶段完成` : "等待开始";

  if (runningStageKey) {
    percent = Math.min(99, Math.max(percent + Math.round(stagePercent * 0.5), 1));
    status = "active";
    detail = `${getNodeLabel(runningStageKey)} 进行中`;
  } else if (failedStageKey) {
    percent = Math.min(99, Math.max(percent + Math.round(stagePercent * 0.5), 1));
    status = "exception";
    detail = `${getNodeLabel(failedStageKey)} 执行失败`;
  } else if (taskStatus === "running") {
    const fallbackPercent = Math.max(percent, 10);
    percent = Object.keys(states).length > 0 ? fallbackPercent : 10;
    status = "active";
    detail = completedStages > 0 ? `${completedStages}/${totalStages} 阶段完成` : "任务运行中";
  } else if (taskStatus === "pending") {
    percent = completedStages > 0 ? percent : 0;
    detail = completedStages > 0 ? `${completedStages}/${totalStages} 阶段完成` : "等待开始";
  } else {
    const meta = getTaskStatusMeta(record.status);
    percent = Math.max(percent, meta.progress);
    status = meta.color === "error" ? "exception" : "normal";
    detail = completedStages > 0 ? `${completedStages}/${totalStages} 阶段完成` : meta.label;
  }

  return { percent, status, detail };
}

export function TasksPage() {
  const [keyword, setKeyword] = useState("");
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const navigate = useNavigate();

  const taskQuery = useQuery({
    queryKey: ["cleaning", "tasks"],
    queryFn: listCleaningTasks,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data || data.length === 0) {
        return 10_000;
      }
      const hasRunning = data.some((task: CleaningTaskSummary) => isActiveTaskStatus(task.status));
      return hasRunning ? 3_000 : 15_000;
    },
    refetchIntervalInBackground: true,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
    placeholderData: [],
  });

  const tasks = taskQuery.data || [];

  const queryClient = useQueryClient();
  const deleteMutation = useMutation({
    mutationFn: deleteCleaningTask,
    onSuccess: () => {
      message.success("任务已删除");
      queryClient.invalidateQueries({ queryKey: ["cleaning", "tasks"] });
    },
    onError: () => {
      message.error("删除失败");
    },
  });

  const filteredTasks = useMemo(() => {
    return tasks.filter((task) => {
      const matchesKeyword =
        keyword.length === 0 ||
        task.id.toLowerCase().includes(keyword.toLowerCase()) ||
        getWorkflowSearchText(task.workflow_name).toLowerCase().includes(keyword.toLowerCase());
      const matchesStatus = !statusFilter || task.status === statusFilter;
      return matchesKeyword && matchesStatus;
    });
  }, [keyword, statusFilter, tasks]);

  const columns: ColumnsType<CleaningTaskSummary> = [
    {
      title: "任务 ID",
      dataIndex: "id",
      key: "id",
      ellipsis: true,
    },
    {
      title: "工作流",
      dataIndex: "workflow_name",
      key: "workflow_name",
      render: (value: string) => getWorkflowLabel(value),
    },
    {
      title: "状态",
      dataIndex: "status",
      key: "status",
      render: (_value: string, record) => <TaskStatusTag status={record.status} label={record.status_label} />,
    },
    {
      title: "节点进度",
      key: "nodes",
      width: 220,
      render: (_value, record) => {
        const states = record.node_states;
        if (!states || Object.keys(states).length === 0) {
          if (record.status === "running" || record.status === "pending") {
            return (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                等待开始
              </Typography.Text>
            );
          }
          return (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              --
            </Typography.Text>
          );
        }
        return (
          <Space size={2} wrap>
            {Object.entries(states).map(([node, info]) => {
              const label = getNodeLabel(node);
              const color = STATUS_COLOR[normalizeStatus(info.status)] || "default";
              const statusText = info.status_label || getTaskStatusMeta(info.status).label;
              const tooltip = `${label}：${statusText}${info.hint ? `（${info.hint}）` : ""}`;
              return (
                <Tooltip key={node} title={tooltip}>
                  <Tag color={color} style={{ fontSize: 11, padding: "0 4px", margin: 0, lineHeight: "18px" }}>
                    {label}
                  </Tag>
                </Tooltip>
              );
            })}
          </Space>
        );
      },
    },
    {
      title: "阶段进度",
      key: "progress",
      width: 220,
      render: (_value, record) => {
        const progress = getStageProgress(record);
        return (
          <div style={{ minWidth: 180 }}>
            <Progress percent={progress.percent} size="small" status={progress.status} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {progress.detail}
            </Typography.Text>
          </div>
        );
      },
    },
    {
      title: "总行数",
      dataIndex: "total_rows",
      key: "total_rows",
      render: (value?: number | null) => formatNumber(value),
    },
    {
      title: "质量分",
      dataIndex: "quality_score",
      key: "quality_score",
      render: (value?: number | null) => formatPercent(value),
    },
    {
      title: "创建时间",
      dataIndex: "created_at",
      key: "created_at",
      render: (value: string) => formatDateTime(value),
    },
    {
      title: "操作",
      key: "actions",
      render: (_value, record) => (
        <Space>
          <Button type="link" icon={<EyeOutlined />} onClick={() => navigate(`/tasks/${record.id}`)}>
            查看详情
          </Button>
          <Popconfirm
            title="确认删除"
            description="删除后数据将无法恢复"
            onConfirm={() => deleteMutation.mutate(record.id)}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
          >
            <Button type="link" danger icon={<DeleteOutlined />} loading={deleteMutation.isPending}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div className="page-shell">
      <PageIntro title="任务列表" subtitle="支持按状态与关键字过滤，并轮询展示最新任务状态。" />

      <Row gutter={[16, 16]}>
        <Col xs={24} md={8}>
          <MetricCard title="任务总数" value={formatNumber(tasks.length)} />
        </Col>
        <Col xs={24} md={8}>
          <MetricCard title="运行中" value={formatNumber(tasks.filter((item) => item.status === "running").length)} />
        </Col>
        <Col xs={24} md={8}>
          <MetricCard title="已成功" value={formatNumber(tasks.filter((item) => item.status === "success").length)} />
        </Col>
      </Row>

      <Card bordered={false} style={{ marginTop: 16 }}>
        <Space wrap style={{ marginBottom: 16 }}>
          <Input.Search
            placeholder="搜索任务 ID / 工作流"
            allowClear
            style={{ width: 280 }}
            onSearch={(value) => setKeyword(value)}
            onChange={(event) => setKeyword(event.target.value)}
          />
          <Select
            allowClear
            placeholder="按状态筛选"
            style={{ width: 180 }}
            value={statusFilter}
            onChange={(value) => setStatusFilter(value)}
            options={[
              { label: "待执行", value: "pending" },
              { label: "运行中", value: "running" },
              { label: "成功", value: "success" },
              { label: "失败", value: "failed" },
              { label: "暂停", value: "paused" },
              { label: "回滚", value: "rollback" },
            ]}
          />
        </Space>
        <Table<CleaningTaskSummary>
          rowKey="id"
          loading={taskQuery.isLoading}
          columns={columns}
          dataSource={filteredTasks}
          pagination={{ pageSize: 10 }}
        />
      </Card>
    </div>
  );
}
