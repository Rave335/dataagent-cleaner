import { DeleteOutlined, ReloadOutlined } from "@ant-design/icons";
import { Button, Card, Col, Descriptions, Popconfirm, Row, Space, Table, Tag, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageIntro } from "@/components/common/PageIntro";
import { SystemHealthPanel } from "@/components/monitoring/SystemHealthPanel";
import { DEFAULT_WORKFLOW_YAML } from "@/constants/workflow";
import { listAuthSessions, revokeAuthSession } from "@/services/api/auth";
import { getHealthCheck } from "@/services/api/health";
import { API_BASE_URL } from "@/services/http";
import { useAuthStore } from "@/stores/auth";
import type { AuthSessionRead } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { decodeJwtPayload, formatDateTime, truncateMiddle } from "@/utils/format";

const sessionColumns: ColumnsType<AuthSessionRead> = [
  {
    title: "会话 ID",
    dataIndex: "session_id",
    key: "session_id",
    render: (value: string) => <Typography.Text code>{truncateMiddle(value, 10, 8)}</Typography.Text>,
  },
  {
    title: "IP",
    dataIndex: "client_ip",
    key: "client_ip",
    render: (value?: string | null) => value || "--",
  },
  {
    title: "浏览器 / 设备",
    dataIndex: "user_agent",
    key: "user_agent",
    render: (value?: string | null) => (
      <Typography.Text ellipsis={{ tooltip: value || undefined }} style={{ maxWidth: 220, display: "inline-block" }}>
        {value || "--"}
      </Typography.Text>
    ),
  },
  {
    title: "创建时间",
    dataIndex: "created_at",
    key: "created_at",
    render: (value?: string | null) => formatDateTime(value),
  },
  {
    title: "过期时间",
    dataIndex: "expires_at",
    key: "expires_at",
    render: (value?: string | null) => formatDateTime(value),
  },
  {
    title: "状态",
    key: "current",
    render: (_value, record) => (record.current ? <Tag color="blue">当前会话</Tag> : <Tag color="green">在线</Tag>),
  },
];

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { accessToken, refreshToken, username, role, sessionId } = useAuthStore();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: getHealthCheck,
    refetchInterval: 60_000,
  });

  const sessionsQuery = useQuery({
    queryKey: ["auth", "sessions", username],
    queryFn: listAuthSessions,
    enabled: Boolean(username),
    select: (response) => response.items,
  });

  const revokeMutation = useMutation({
    mutationFn: revokeAuthSession,
    onSuccess: (_, revokedSessionId) => {
      message.success(`已撤销会话 ${truncateMiddle(revokedSessionId, 8, 6)}`);
      queryClient.invalidateQueries({ queryKey: ["auth", "sessions", username] });
    },
    onError: (error) => {
      message.error(`撤销失败：${getErrorMessage(error)}`);
    },
  });

  const accessClaims = decodeJwtPayload(accessToken);
  const refreshClaims = decodeJwtPayload(refreshToken);
  const sessionItems = sessionsQuery.data || [];

  return (
    <div className="page-shell">
      <PageIntro
        title="系统设置"
        subtitle="汇总当前登录会话、接口地址、默认工作流定义和基础中间件状态。"
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="当前会话">
            <Descriptions column={1} size="small">
              <Descriptions.Item label="用户名">{username || "--"}</Descriptions.Item>
              <Descriptions.Item label="角色">{role || "--"}</Descriptions.Item>
              <Descriptions.Item label="会话 ID">{sessionId || "--"}</Descriptions.Item>
              <Descriptions.Item label="接口地址">{API_BASE_URL}</Descriptions.Item>
              <Descriptions.Item label="访问令牌载荷">
                <Typography.Paragraph className="code-preview">
                  <pre>{JSON.stringify(accessClaims, null, 2)}</pre>
                </Typography.Paragraph>
              </Descriptions.Item>
              <Descriptions.Item label="刷新令牌载荷">
                <Typography.Paragraph className="code-preview">
                  <pre>{JSON.stringify(refreshClaims, null, 2)}</pre>
                </Typography.Paragraph>
              </Descriptions.Item>
            </Descriptions>
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <SystemHealthPanel
            health={healthQuery.data}
            loading={healthQuery.isFetching}
            onRefresh={() => healthQuery.refetch()}
          />
        </Col>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="前端能力说明">
            <Space direction="vertical" size={10}>
              <Typography.Text>1. 已支持 JWT 登录、自动刷新和安全退出。</Typography.Text>
              <Typography.Text>2. 数据源、任务、规则和健康检查页面已接入真实后端接口。</Typography.Text>
              <Typography.Text>3. 用户、角色和审计查询页面已接入后台接口。</Typography.Text>
              <Typography.Text>4. 当前已支持读取和撤销当前登录用户的会话记录。</Typography.Text>
              <Typography.Text>5. 任务进度当前使用轮询方式，后续可切换为 SSE 或 WebSocket 实时推送。</Typography.Text>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card
        bordered={false}
        title="会话管理"
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => sessionsQuery.refetch()} loading={sessionsQuery.isFetching}>
              刷新会话
            </Button>
          </Space>
        }
        style={{ marginTop: 16 }}
      >
        <Table<AuthSessionRead>
          rowKey="session_id"
          loading={sessionsQuery.isFetching && !sessionsQuery.data}
          dataSource={sessionItems}
          columns={[
            ...sessionColumns,
            {
              title: "操作",
              key: "action",
              render: (_value, record) => (
                <Popconfirm
                  title="确认撤销该会话？"
                  description="撤销后，该设备下次刷新令牌时会失效。"
                  onConfirm={() => revokeMutation.mutate(record.session_id)}
                  okText="确认"
                  cancelText="取消"
                  disabled={record.current}
                >
                  <Button
                    danger
                    type="text"
                    icon={<DeleteOutlined />}
                    disabled={record.current || revokeMutation.isPending}
                    loading={revokeMutation.variables === record.session_id && revokeMutation.isPending}
                  >
                    撤销
                  </Button>
                </Popconfirm>
              ),
            },
          ]}
          pagination={{ pageSize: 5 }}
          locale={{ emptyText: "当前没有可显示的会话记录" }}
        />
      </Card>

      <Card bordered={false} title="默认工作流 YAML" style={{ marginTop: 16 }}>
        <Typography.Paragraph className="code-preview">
          <pre>{DEFAULT_WORKFLOW_YAML}</pre>
        </Typography.Paragraph>
      </Card>
    </div>
  );
}
