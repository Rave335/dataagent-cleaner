import { DeleteOutlined, EyeOutlined } from "@ant-design/icons";
import { Button, Card, Col, Input, Popconfirm, Progress, Row, Select, Space, Table, Tag, Tooltip, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { MetricCard } from "@/components/common/MetricCard";
import { PageIntro } from "@/components/common/PageIntro";
import { TaskStatusTag } from "@/components/common/StatusTag";
import { deleteCleaningTask, listCleaningTasks } from "@/services/api/cleaning";
import type { CleaningTaskSummary } from "@/types/api";
import { formatDateTime, formatNumber, formatPercent, getTaskStatusMeta } from "@/utils/format";

const NODE_LABELS: Record<string, string> = {
  profiler: "画像",
  rule_caller: "规则",
  semantic_caller: "语义",
  sanitizer: "脱敏",
  validator: "校验",
  evolver: "演化",
};

const STATUS_COLOR: Record<string, string> = {
  success: "green",
  running: "blue",
  failed: "red",
  error: "red",
  skipped: "default",
};

export function TasksPage() {
  const [keyword, setKeyword] = useState("");
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const navigate = useNavigate();

  const taskQuery = useQuery({
    queryKey: ["cleaning", "tasks"],
    queryFn: listCleaningTasks,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data || data.length === 0) return 10_000;
      const hasRunning = data.some((t: CleaningTaskSummary) => t.status === "running" || t.status === "pending");
      return hasRunning ? 3_000 : 15_000;
    },
    placeholderData: []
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
        task.workflow_name.toLowerCase().includes(keyword.toLowerCase());
      const matchesStatus = !statusFilter || task.status === statusFilter;
      return matchesKeyword && matchesStatus;
    });
  }, [keyword, statusFilter, tasks]);

  const columns: ColumnsType<CleaningTaskSummary> = [
    {
      title: "任务 ID",
      dataIndex: "id",
      key: "id",
      ellipsis: true
    },
    {
      title: "工作流",
      dataIndex: "workflow_name",
      key: "workflow_name"
    },
    {
      title: "状态",
      dataIndex: "status",
      key: "status",
      render: (value: string) => <TaskStatusTag status={value} />
    },
    {
      title: "节点进度",
      key: "nodes",
      width: 200,
      render: (_value, record) => {
        const states = record.node_states;
        if (!states || Object.keys(states).length === 0) {
          if (record.status === "running" || record.status === "pending") {
            return <Typography.Text type="secondary" style={{ fontSize: 12 }}>等待开始</Typography.Text>;
          }
          return <Typography.Text type="secondary" style={{ fontSize: 12 }}>--</Typography.Text>;
        }
        return (
          <Space size={2} wrap>
            {Object.entries(states).map(([node, info]) => {
              const label = NODE_LABELS[node] || node;
              const color = STATUS_COLOR[info.status] || "default";
              const tooltip = `${node}: ${info.status}${info.hint ? ` (${info.hint})` : ""}`;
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
      }
    },
    {
      title: "阶段进度",
      key: "progress",
      render: (_value, record) => {
        const meta = getTaskStatusMeta(record.status);
        let percent = meta.progress;
        if (record.status === "running" && record.total_rows && record.total_rows > 0) {
          percent = Math.round(((record.cleaned_rows || 0) / record.total_rows) * 100);
        }
        return <Progress percent={percent} size="small" showInfo={false} status={meta.color === "error" ? "exception" : "normal"} />;
      }
    },
    {
      title: "总行数",
      dataIndex: "total_rows",
      key: "total_rows",
      render: (value?: number | null) => formatNumber(value)
    },
    {
      title: "质量分",
      dataIndex: "quality_score",
      key: "quality_score",
      render: (value?: number | null) => formatPercent(value)
    },
    {
      title: "创建时间",
      dataIndex: "created_at",
      key: "created_at",
      render: (value: string) => formatDateTime(value)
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
      )
    }
  ];

  return (
    <div className="page-shell">
      <PageIntro title="任务列表" subtitle="支持按状态与关键词过滤，并轮询展示最新任务态。" />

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
              { label: "回滚", value: "rollback" }
            ]}
          />
        </Space>
        <Table<CleaningTaskSummary>
          rowKey="id"
          loading={taskQuery.isFetching && !taskQuery.data}
          columns={columns}
          dataSource={filteredTasks}
          pagination={{ pageSize: 10 }}
        />
      </Card>
    </div>
  );
}
