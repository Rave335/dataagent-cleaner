import { ReloadOutlined, SaveOutlined } from "@ant-design/icons";
import { Button, Card, Checkbox, Col, Descriptions, Divider, Row, Space, Table, Tag, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { PageIntro } from "@/components/common/PageIntro";
import { getRolePermissions, listPermissions, listRoles, updateRolePermissions } from "@/services/api/admin";
import type { PermissionDescriptorRead, RoleRead, UserRolePermissionRead } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime } from "@/utils/format";

const ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  operator: "操作员",
  viewer: "观察者",
};

const GROUP_LABELS: Record<string, string> = {
  cleaning: "清洗任务",
  data_sources: "数据源",
  monitor: "监控",
  rules: "规则",
};

const columns: ColumnsType<RoleRead> = [
  {
    title: "角色",
    dataIndex: "name",
    key: "name",
    render: (value: string) => (
      <Space direction="vertical" size={0}>
        <Typography.Text>{ROLE_LABELS[value] ?? value}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {value}
        </Typography.Text>
      </Space>
    ),
  },
  {
    title: "说明",
    dataIndex: "description",
    key: "description",
    ellipsis: true,
    render: (value: string | null, record) => value || `${ROLE_LABELS[record.name] ?? record.name}角色`,
  },
  {
    title: "状态",
    dataIndex: "is_active",
    key: "is_active",
    render: (value: boolean) => <Tag color={value ? "green" : "default"}>{value ? "启用" : "停用"}</Tag>,
  },
  { title: "创建时间", dataIndex: "created_at", key: "created_at", render: (value: string) => formatDateTime(value) },
];

export function RolesPage() {
  const queryClient = useQueryClient();
  const [selectedRole, setSelectedRole] = useState<string | null>(null);
  const [draftPermissions, setDraftPermissions] = useState<string[]>([]);

  const rolesQuery = useQuery({
    queryKey: ["admin", "roles"],
    queryFn: listRoles,
    staleTime: 30_000,
    placeholderData: [],
  });

  const permissionsQuery = useQuery({
    queryKey: ["admin", "permissions"],
    queryFn: listPermissions,
    staleTime: 30_000,
    placeholderData: { items: [] },
  });

  const currentPermissionsQuery = useQuery<UserRolePermissionRead>({
    queryKey: ["admin", "roles", selectedRole, "permissions"],
    queryFn: () => getRolePermissions(selectedRole as string),
    enabled: Boolean(selectedRole),
    staleTime: 30_000,
  });

  const saveMutation = useMutation({
    mutationFn: ({ roleName, permissions }: { roleName: string; permissions: string[] }) =>
      updateRolePermissions(roleName, { permissions }),
    onSuccess: async (_, variables) => {
      message.success(`已更新 ${variables.roleName} 的权限`);
      await queryClient.invalidateQueries({ queryKey: ["admin", "roles"] });
      await queryClient.invalidateQueries({ queryKey: ["admin", "roles", variables.roleName, "permissions"] });
    },
    onError: (error) => {
      message.error(`保存失败：${getErrorMessage(error)}`);
    },
  });

  const roles = rolesQuery.data || [];
  const permissionCatalog = permissionsQuery.data?.items || [];
  const selectedPermissions = currentPermissionsQuery.data?.permissions || [];
  const selectedDraftPermissions = draftPermissions.length > 0 ? draftPermissions : selectedPermissions;

  const permissionGroups = useMemo(() => {
    const grouped: Record<string, PermissionDescriptorRead[]> = {
      cleaning: [],
      data_sources: [],
      monitor: [],
      rules: [],
    };
    for (const item of permissionCatalog) {
      const category = item.code.split(":")[0];
      if (!grouped[category]) {
        grouped[category] = [];
      }
      grouped[category].push(item);
    }
    return grouped;
  }, [permissionCatalog]);

  const summary = useMemo(
    () => ({
      total: roles.length,
      active: roles.filter((item) => item.is_active).length,
      editable: roles.filter((item) => ["admin", "operator", "viewer"].includes(item.name)).length,
    }),
    [roles]
  );

  return (
    <div className="page-shell">
      <PageIntro
        title="角色管理"
        subtitle="编辑 admin / operator / viewer 的权限，并立即保存到后端。"
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => rolesQuery.refetch()} loading={rolesQuery.isFetching}>
              刷新角色
            </Button>
            <Button icon={<ReloadOutlined />} onClick={() => permissionsQuery.refetch()} loading={permissionsQuery.isFetching}>
              刷新权限
            </Button>
          </Space>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} md={8}>
          <Card bordered={false}>
            <Typography.Text type="secondary">角色总数</Typography.Text>
            <div className="metric-value">{summary.total}</div>
          </Card>
        </Col>
        <Col xs={24} md={8}>
          <Card bordered={false}>
            <Typography.Text type="secondary">启用角色</Typography.Text>
            <div className="metric-value">{summary.active}</div>
          </Card>
        </Col>
        <Col xs={24} md={8}>
          <Card bordered={false}>
            <Typography.Text type="secondary">内置角色</Typography.Text>
            <div className="metric-value">{summary.editable}</div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={12}>
          <Card bordered={false} title="角色列表">
            <Table<RoleRead>
              rowKey="id"
              loading={rolesQuery.isFetching && !rolesQuery.data}
              columns={columns}
              dataSource={roles}
              pagination={false}
              locale={{ emptyText: "暂无角色数据" }}
              onRow={(record) => ({
                onClick: () => {
                  setSelectedRole(record.name);
                  setDraftPermissions([]);
                },
              })}
            />
          </Card>
        </Col>
        <Col xs={24} xl={12}>
          <Card bordered={false} title="权限编辑器">
            {selectedRole ? (
              <Space direction="vertical" size={16} style={{ width: "100%" }}>
                <Descriptions column={1} size="small">
                  <Descriptions.Item label="角色代码">{selectedRole}</Descriptions.Item>
                  <Descriptions.Item label="角色名称">{ROLE_LABELS[selectedRole] ?? selectedRole}</Descriptions.Item>
                  <Descriptions.Item label="当前权限">
                    <Space wrap>
                      {selectedPermissions.map((permission) => (
                        <Tag key={permission} color="blue">
                          {permission}
                        </Tag>
                      ))}
                    </Space>
                  </Descriptions.Item>
                </Descriptions>

                <Divider style={{ margin: "8px 0" }} />

                {Object.entries(permissionGroups).map(([groupName, items]) => (
                  <div key={groupName}>
                    <Typography.Text strong>{GROUP_LABELS[groupName] ?? groupName}</Typography.Text>
                    <div style={{ marginTop: 8 }}>
                      <Checkbox.Group
                        style={{ width: "100%" }}
                        value={selectedDraftPermissions}
                        onChange={(checkedValues) => setDraftPermissions(checkedValues as string[])}
                      >
                        <Space direction="vertical" style={{ width: "100%" }}>
                          {items.map((item) => (
                            <Checkbox key={item.code} value={item.code}>
                              {item.code}
                              <Typography.Text type="secondary" style={{ marginLeft: 8 }}>
                                {item.label}
                              </Typography.Text>
                            </Checkbox>
                          ))}
                        </Space>
                      </Checkbox.Group>
                    </div>
                  </div>
                ))}

                <Space>
                  <Button
                    type="primary"
                    icon={<SaveOutlined />}
                    loading={saveMutation.isPending}
                    onClick={() =>
                      saveMutation.mutate({
                        roleName: selectedRole,
                        permissions: selectedDraftPermissions,
                      })
                    }
                  >
                    保存权限
                  </Button>
                  <Button onClick={() => setDraftPermissions(selectedPermissions)}>重置</Button>
                </Space>
              </Space>
            ) : (
              <Typography.Text type="secondary">请选择一个角色以编辑其权限。</Typography.Text>
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
}
