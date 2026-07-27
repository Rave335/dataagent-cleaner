import {
  DeleteOutlined,
  KeyOutlined,
  LaptopOutlined,
  LogoutOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SaveOutlined,
  UserOutlined,
} from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  Popconfirm,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageIntro } from "@/components/common/PageIntro";
import { SystemHealthPanel } from "@/components/monitoring/SystemHealthPanel";
import { listAuthSessions, revokeAuthSession, changePassword } from "@/services/api/auth";
import { getHealthCheck } from "@/services/api/health";
import { useAuthStore } from "@/stores/auth";
import type { AuthSessionRead } from "@/types/api";
import {
  CLEANING_OUTPUT_FORMAT_OPTIONS,
  CLEANING_SANITIZER_OPTIONS,
  readCleaningPreferences,
  saveCleaningPreferences,
  type CleaningPreferences,
} from "@/utils/cleaningPreferences";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime, truncateMiddle } from "@/utils/format";
import { WORKFLOW_OPTIONS } from "@/utils/workflow";

interface PasswordFormValues {
  currentPassword: string;
  newPassword: string;
  confirmPassword: string;
}

const ROLE_META: Record<string, { label: string; color: string }> = {
  admin: { label: "管理员", color: "purple" },
  operator: { label: "操作员", color: "blue" },
  viewer: { label: "观察者", color: "default" },
};

function getRoleMeta(role?: string | null): { label: string; color: string } {
  return ROLE_META[String(role || "").toLowerCase()] || { label: role || "未知角色", color: "default" };
}

function getDeviceLabel(userAgent?: string | null): string {
  const value = String(userAgent || "");
  const browser = value.includes("Edg/")
    ? "Microsoft Edge"
    : value.includes("Chrome/")
      ? "Chrome"
      : value.includes("Firefox/")
        ? "Firefox"
        : value.includes("Safari/")
          ? "Safari"
          : "未知浏览器";
  const device = /mobile|android|iphone|ipad/i.test(value) ? "移动设备" : "桌面设备";
  return `${browser}（${device}）`;
}

const sessionColumns: ColumnsType<AuthSessionRead> = [
  {
    title: "设备",
    key: "device",
    render: (_value, record) => (
      <Space size={8}>
        <LaptopOutlined style={{ color: "#2563eb" }} />
        <Typography.Text ellipsis={{ tooltip: record.user_agent || undefined }} style={{ maxWidth: 240 }}>
          {getDeviceLabel(record.user_agent)}
        </Typography.Text>
      </Space>
    ),
  },
  {
    title: "登录位置",
    dataIndex: "client_ip",
    key: "client_ip",
    render: (value?: string | null) => value || "未记录",
  },
  {
    title: "最近活动",
    dataIndex: "updated_at",
    key: "updated_at",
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
    render: (_value, record) => (record.current ? <Tag color="blue">当前设备</Tag> : <Tag color="green">已登录</Tag>),
  },
];

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { username, role, sessionId } = useAuthStore();
  const [passwordForm] = Form.useForm<PasswordFormValues>();
  const [preferencesForm] = Form.useForm<CleaningPreferences>();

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

  const invalidateSessions = () =>
    queryClient.invalidateQueries({ queryKey: ["auth", "sessions", username] });

  const revokeMutation = useMutation({
    mutationFn: revokeAuthSession,
    onSuccess: (_result, revokedSessionId) => {
      message.success(`已退出设备 ${truncateMiddle(revokedSessionId, 8, 6)}`);
      void invalidateSessions();
    },
    onError: (error) => {
      message.error(`退出失败：${getErrorMessage(error)}`);
    },
  });

  const revokeOtherSessionsMutation = useMutation({
    mutationFn: (sessionIds: string[]) => Promise.all(sessionIds.map((item) => revokeAuthSession(item))),
    onSuccess: (_result, sessionIds) => {
      message.success(`已退出 ${sessionIds.length} 个其他登录设备`);
      void invalidateSessions();
    },
    onError: (error) => {
      message.error(`退出其他设备失败：${getErrorMessage(error)}`);
    },
  });

  const changePasswordMutation = useMutation({
    mutationFn: (values: PasswordFormValues) =>
      changePassword(values.currentPassword, values.newPassword),
    onSuccess: (result) => {
      passwordForm.resetFields();
      const sessionHint =
        result.other_sessions_revoked > 0
          ? `，已退出 ${result.other_sessions_revoked} 个其他登录设备`
          : "";
      message.success(`密码已更新${sessionHint}`);
      void invalidateSessions();
    },
    onError: (error) => {
      message.error(`密码更新失败：${getErrorMessage(error)}`);
    },
  });

  const sessionItems = sessionsQuery.data || [];
  const otherSessionIds = sessionItems.filter((item) => !item.current).map((item) => item.session_id);
  const roleMeta = getRoleMeta(role);

  const handleSavePreferences = (values: CleaningPreferences) => {
    saveCleaningPreferences(values);
    message.success("清洗偏好已保存，新建上传任务时会自动使用");
  };

  return (
    <div className="page-shell">
      <PageIntro
        title="设置中心"
        subtitle="管理账户安全、常用清洗偏好和登录设备。"
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={14}>
          <Card bordered={false} className="settings-profile-card">
            <div className="settings-profile-leading">
              <div className="settings-profile-icon">
                <UserOutlined />
              </div>
              <div>
                <Typography.Text className="settings-profile-kicker">当前登录账户</Typography.Text>
                <Typography.Title level={3} className="settings-profile-name">
                  {username || "未识别用户"}
                </Typography.Title>
                <Space wrap size={[8, 8]}>
                  <Tag color={roleMeta.color}>{roleMeta.label}</Tag>
                  <Tag color="blue">当前设备已受保护</Tag>
                </Space>
              </div>
            </div>

            <Descriptions className="settings-profile-details" column={{ xs: 1, sm: 2 }} size="small">
              <Descriptions.Item label="登录会话">
                {sessionId ? <Typography.Text code>{truncateMiddle(sessionId, 10, 8)}</Typography.Text> : "--"}
              </Descriptions.Item>
              <Descriptions.Item label="已登录设备">{sessionItems.length} 台</Descriptions.Item>
            </Descriptions>
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <SystemHealthPanel
            health={healthQuery.data}
            loading={healthQuery.isFetching}
            onRefresh={() => healthQuery.refetch()}
          />
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={14}>
          <Card
            bordered={false}
            title={
              <Space>
                <SaveOutlined />
                <span>清洗偏好</span>
              </Space>
            }
            extra={<Typography.Text type="secondary">仅保存在当前浏览器</Typography.Text>}
          >
            <Typography.Paragraph type="secondary" className="settings-card-note">
              用于上传与预览页面的新任务初始配置，仍可在提交前按任务单独调整。
            </Typography.Paragraph>
            <Form<CleaningPreferences>
              form={preferencesForm}
              layout="vertical"
              initialValues={readCleaningPreferences()}
              onFinish={handleSavePreferences}
            >
              <Row gutter={[16, 0]}>
                <Col xs={24} md={8}>
                  <Form.Item label="默认工作流" name="workflowName" rules={[{ required: true, message: "请选择默认工作流" }]}>
                    <Select options={WORKFLOW_OPTIONS} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  <Form.Item label="默认输出格式" name="outputFormat" rules={[{ required: true, message: "请选择输出格式" }]}>
                    <Select options={CLEANING_OUTPUT_FORMAT_OPTIONS} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  <Form.Item label="默认脱敏策略" name="sanitizerStrategy" rules={[{ required: true, message: "请选择脱敏策略" }]}>
                    <Select options={CLEANING_SANITIZER_OPTIONS} />
                  </Form.Item>
                </Col>
              </Row>
              <Button type="primary" icon={<SaveOutlined />} htmlType="submit">
                保存清洗偏好
              </Button>
            </Form>
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Card
            bordered={false}
            title={
              <Space>
                <KeyOutlined />
                <span>密码安全</span>
              </Space>
            }
          >
            <Alert
              type="info"
              showIcon
              message="修改密码后，其他已登录设备会自动退出。"
              style={{ marginBottom: 16 }}
            />
            <Form<PasswordFormValues>
              form={passwordForm}
              layout="vertical"
              onFinish={(values) => changePasswordMutation.mutate(values)}
            >
              <Form.Item label="当前密码" name="currentPassword" rules={[{ required: true, message: "请输入当前密码" }]}>
                <Input.Password autoComplete="current-password" />
              </Form.Item>
              <Form.Item
                label="新密码"
                name="newPassword"
                rules={[
                  { required: true, message: "请输入新密码" },
                  { min: 8, message: "新密码至少需要 8 个字符" },
                ]}
              >
                <Input.Password autoComplete="new-password" />
              </Form.Item>
              <Form.Item
                label="确认新密码"
                name="confirmPassword"
                dependencies={["newPassword"]}
                rules={[
                  { required: true, message: "请再次输入新密码" },
                  ({ getFieldValue }) => ({
                    validator(_, value) {
                      return !value || getFieldValue("newPassword") === value
                        ? Promise.resolve()
                        : Promise.reject(new Error("两次输入的新密码不一致"));
                    },
                  }),
                ]}
              >
                <Input.Password autoComplete="new-password" />
              </Form.Item>
              <Button
                icon={<SafetyCertificateOutlined />}
                htmlType="submit"
                loading={changePasswordMutation.isPending}
              >
                更新密码
              </Button>
            </Form>
          </Card>
        </Col>
      </Row>

      <Card
        bordered={false}
        title={
          <Space>
            <LaptopOutlined />
            <span>登录设备</span>
          </Space>
        }
        extra={
          <Space wrap>
            <Typography.Text type="secondary">其他设备 {otherSessionIds.length} 台</Typography.Text>
            <Popconfirm
              title="确认退出其他设备？"
              description="其他设备上的登录会话将立即失效，当前设备不会退出。"
              onConfirm={() => revokeOtherSessionsMutation.mutate(otherSessionIds)}
              okText="退出其他设备"
              cancelText="取消"
              disabled={otherSessionIds.length === 0}
            >
              <Button
                danger
                icon={<LogoutOutlined />}
                disabled={otherSessionIds.length === 0 || revokeOtherSessionsMutation.isPending}
                loading={revokeOtherSessionsMutation.isPending}
              >
                退出其他设备
              </Button>
            </Popconfirm>
            <Button icon={<ReloadOutlined />} onClick={() => sessionsQuery.refetch()} loading={sessionsQuery.isFetching}>
              刷新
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
                  title="确认退出该设备？"
                  description="退出后，该设备需要重新登录。"
                  onConfirm={() => revokeMutation.mutate(record.session_id)}
                  okText="退出"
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
                    退出
                  </Button>
                </Popconfirm>
              ),
            },
          ]}
          pagination={{ pageSize: 5, hideOnSinglePage: true }}
          locale={{ emptyText: "暂未获取到登录设备记录" }}
        />
      </Card>
    </div>
  );
}
