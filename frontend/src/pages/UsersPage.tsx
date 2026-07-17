import { ReloadOutlined } from "@ant-design/icons";
import { Button, Card, Col, Descriptions, Row, Select, Space, Table, Tag, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { PageIntro } from "@/components/common/PageIntro";
import { getUser, listUsers, updateUserRole } from "@/services/api/admin";
import { useAuthStore } from "@/stores/auth";
import type { UserAccountRead } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime } from "@/utils/format";

const ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  operator: "操作员",
  viewer: "观察者",
};

const USER_ROLE_OPTIONS = [
  { label: "管理员", value: "admin" },
  { label: "操作员", value: "operator" },
  { label: "观察者", value: "viewer" },
];

const columns: ColumnsType<UserAccountRead> = [
  { title: "用户名", dataIndex: "username", key: "username" },
  { title: "显示名", dataIndex: "display_name", key: "display_name", render: (value?: string | null) => value || "--" },
  {
    title: "角色",
    key: "role",
    render: (_value, record) => <Tag color="blue">{ROLE_LABELS[record.role.name] ?? record.role.name}</Tag>,
  },
  {
    title: "状态",
    dataIndex: "is_active",
    key: "is_active",
    render: (value: boolean) => <Tag color={value ? "green" : "default"}>{value ? "启用" : "停用"}</Tag>,
  },
  { title: "最近登录", dataIndex: "last_login_at", key: "last_login_at", render: (value?: string | null) => formatDateTime(value) },
  { title: "创建时间", dataIndex: "created_at", key: "created_at", render: (value: string) => formatDateTime(value) },
];

export function UsersPage() {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const currentRole = useAuthStore((state) => state.role);

  const usersQuery = useQuery({
    queryKey: ["admin", "users"],
    queryFn: listUsers,
    staleTime: 30_000,
    placeholderData: [],
  });

  const selectedUserQuery = useQuery({
    queryKey: ["admin", "users", selectedId],
    queryFn: () => getUser(selectedId as string),
    enabled: Boolean(selectedId),
    staleTime: 30_000,
  });

  const roleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: string }) => updateUserRole(userId, role),
    onSuccess: () => {
      message.success("角色更新成功");
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "users", selectedId] });
    },
    onError: (error) => {
      message.error(`角色更新失败：${getErrorMessage(error)}`);
    },
  });

  const selectedUser = selectedUserQuery.data || null;
  const rows = usersQuery.data || [];

  const summary = useMemo(
    () => ({
      total: rows.length,
      active: rows.filter((item) => item.is_active).length,
      admins: rows.filter((item) => item.role.name === "admin").length,
      operators: rows.filter((item) => item.role.name === "operator").length,
      viewers: rows.filter((item) => item.role.name === "viewer").length,
    }),
    [rows]
  );

  const selectedRole = selectedUser?.role.name || "viewer";
  const canChangeRole = currentRole === "admin";

  return (
    <div className="page-shell">
      <PageIntro
        title="用户管理"
        subtitle="管理员统一管理账号角色。注册只创建操作员，观察者和管理员由管理员在此处调整。"
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => usersQuery.refetch()} loading={usersQuery.isFetching}>
            刷新
          </Button>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <Typography.Text type="secondary">账号总数</Typography.Text>
            <div className="metric-value">{summary.total}</div>
          </Card>
        </Col>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <Typography.Text type="secondary">启用账号</Typography.Text>
            <div className="metric-value">{summary.active}</div>
          </Card>
        </Col>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <Typography.Text type="secondary">管理员</Typography.Text>
            <div className="metric-value">{summary.admins}</div>
          </Card>
        </Col>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <Typography.Text type="secondary">操作员 / 观察者</Typography.Text>
            <div className="metric-value">{summary.operators + summary.viewers}</div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={16}>
          <Card bordered={false} title="账号列表">
            <Table<UserAccountRead>
              rowKey="id"
              loading={usersQuery.isFetching && !usersQuery.data}
              columns={columns}
              dataSource={rows}
              pagination={{ pageSize: 8 }}
              locale={{ emptyText: "暂无账号数据" }}
              onRow={(record) => ({
                onClick: () => setSelectedId(record.id),
              })}
            />
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="账号详情">
            {selectedUser ? (
              <Space direction="vertical" size={12} style={{ width: "100%" }}>
                <Descriptions column={1} size="small">
                  <Descriptions.Item label="ID">{selectedUser.id}</Descriptions.Item>
                  <Descriptions.Item label="用户名">{selectedUser.username}</Descriptions.Item>
                  <Descriptions.Item label="显示名">{selectedUser.display_name || "--"}</Descriptions.Item>
                  <Descriptions.Item label="角色">
                    <Select
                      size="small"
                      style={{ width: 160 }}
                      value={selectedRole}
                      loading={roleMutation.isPending}
                      disabled={!canChangeRole}
                      onChange={(value) => {
                        roleMutation.mutate({ userId: selectedUser.id, role: value });
                      }}
                      options={USER_ROLE_OPTIONS}
                    />
                  </Descriptions.Item>
                  <Descriptions.Item label="状态">{selectedUser.is_active ? "启用" : "停用"}</Descriptions.Item>
                  <Descriptions.Item label="创建时间">{formatDateTime(selectedUser.created_at)}</Descriptions.Item>
                  <Descriptions.Item label="更新时间">{formatDateTime(selectedUser.updated_at)}</Descriptions.Item>
                  <Descriptions.Item label="最近登录">{formatDateTime(selectedUser.last_login_at)}</Descriptions.Item>
                </Descriptions>
                <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
                  {canChangeRole ? "你当前有管理员权限，可直接切换用户角色。" : "你当前不是管理员，只能查看账号信息。"}
                </Typography.Paragraph>
              </Space>
            ) : (
              <Typography.Text type="secondary">请选择一条用户记录查看详情。</Typography.Text>
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
}
