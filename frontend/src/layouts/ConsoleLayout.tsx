import {
  DownOutlined,
  KeyOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { Avatar, Button, Dropdown, Form, Input, Layout, Menu, Modal, Space, Typography, message } from "antd";
import { useMemo, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { NAVIGATION_ITEMS } from "@/constants/navigation";
import { changePassword, logout } from "@/services/api/auth";
import { useAuthStore } from "@/stores/auth";
import { getErrorMessage } from "@/utils/errors";

const { Header, Sider, Content } = Layout;

const ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  operator: "操作员",
  viewer: "观察者",
};

interface ChangePasswordValues {
  current_password: string;
  new_password: string;
  confirm_new_password: string;
}

export function ConsoleLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);
  const [passwordSubmitting, setPasswordSubmitting] = useState(false);
  const [passwordForm] = Form.useForm<ChangePasswordValues>();
  const location = useLocation();
  const navigate = useNavigate();
  const { username, role, refreshToken, clearSession } = useAuthStore();

  const selectedKeys = useMemo(() => {
    const current = NAVIGATION_ITEMS.find((item) =>
      item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path)
    );
    return current ? [current.key] : [];
  }, [location.pathname]);

  const menuItems = useMemo(() => {
    const adminOnlyKeys = new Set(["users", "roles"]);
    const visibleItems =
      role === "admin"
        ? NAVIGATION_ITEMS
        : NAVIGATION_ITEMS.filter((item) => {
            if (adminOnlyKeys.has(item.key)) return false;
            if (role === "operator" && item.key === "audits") return false;
            return true;
          });
    return visibleItems.map((item) => ({
      key: item.key,
      icon: item.icon,
      label: <Link to={item.path}>{item.label}</Link>,
    }));
  }, [role]);

  const closePasswordModal = () => {
    if (passwordSubmitting) {
      return;
    }
    setPasswordModalOpen(false);
    passwordForm.resetFields();
  };

  const openPasswordModal = () => {
    passwordForm.resetFields();
    setPasswordModalOpen(true);
  };

  const handleLogout = async () => {
    try {
      await logout(refreshToken);
    } catch {
      message.warning("退出请求未完成，本地会话已清空。");
    } finally {
      clearSession();
      navigate("/login", { replace: true });
    }
  };

  const handlePasswordSubmit = async () => {
    try {
      const values = await passwordForm.validateFields();
      setPasswordSubmitting(true);
      const result = await changePassword(values.current_password, values.new_password);
      setPasswordModalOpen(false);
      passwordForm.resetFields();
      if (result.other_sessions_revoked > 0) {
        message.success(`密码修改成功，已下线其他 ${result.other_sessions_revoked} 个会话。`);
        return;
      }
      message.success("密码修改成功，请使用新密码进行后续登录。");
    } catch (error) {
      if ((error as { errorFields?: unknown[] }).errorFields) {
        return;
      }
      message.error(`修改密码失败：${getErrorMessage(error)}`);
    } finally {
      setPasswordSubmitting(false);
    }
  };

  return (
    <>
      <Layout style={{ minHeight: "100vh" }}>
        <Sider
          trigger={null}
          collapsible
          collapsed={collapsed}
          breakpoint="lg"
          theme="light"
          width={248}
          style={{ borderRight: "1px solid #e5e7eb" }}
        >
          <div className="app-brand">
            <img className="app-brand-mark" src="/brand-logo.png" alt="DataAgent Logo" />
            {!collapsed ? (
              <div className="app-brand-copy">
                <Typography.Title level={5} style={{ margin: 0 }}>
                  DataAgent
                </Typography.Title>
                <Typography.Text type="secondary">多 Agent 数据清洗台</Typography.Text>
              </div>
            ) : null}
          </div>
          <Menu mode="inline" selectedKeys={selectedKeys} items={menuItems} style={{ borderInlineEnd: "none" }} />
        </Sider>
        <Layout>
          <Header className="app-header">
            <Space className="app-header-left" align="start">
              <Button
                type="text"
                icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
                onClick={() => setCollapsed((value) => !value)}
              />
              <div className="app-header-copy">
                <Typography.Text strong className="app-header-title">
                  多 Agent 数据清洗平台
                </Typography.Text>
                <Typography.Text type="secondary" className="app-header-subtitle">
                  LangGraph + 规则引擎 + GraphRAG
                </Typography.Text>
              </div>
            </Space>
            <Dropdown
              placement="bottomRight"
              trigger={["click"]}
              menu={{
                items: [
                  {
                    key: "change-password",
                    icon: <KeyOutlined />,
                    label: "修改密码",
                    onClick: openPasswordModal,
                  },
                  { type: "divider" },
                  {
                    key: "logout",
                    icon: <LogoutOutlined />,
                    label: "退出登录",
                    onClick: handleLogout,
                  },
                ],
              }}
            >
              <Button
                type="text"
                style={{
                  height: 48,
                  paddingInline: 14,
                  borderRadius: 999,
                  border: "1px solid #dbeafe",
                  background: "#ffffff",
                  boxShadow: "0 8px 24px rgba(37, 99, 235, 0.08)",
                }}
              >
                <Space size={10}>
                  <Avatar icon={<UserOutlined />} style={{ backgroundColor: "#eff6ff", color: "#2563eb" }} />
                  <span style={{ display: "grid", lineHeight: 1.2, textAlign: "left" }}>
                    <Typography.Text strong>{username || "未登录"}</Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {role ? ROLE_LABELS[role] ?? role : "观察者"}
                    </Typography.Text>
                  </span>
                  <DownOutlined style={{ color: "#94a3b8", fontSize: 12 }} />
                </Space>
              </Button>
            </Dropdown>
          </Header>
          <Content className="app-content">
            <Outlet />
          </Content>
        </Layout>
      </Layout>

      <Modal
        title="修改密码"
        open={passwordModalOpen}
        okText="保存新密码"
        cancelText="取消"
        onOk={handlePasswordSubmit}
        onCancel={closePasswordModal}
        confirmLoading={passwordSubmitting}
        maskClosable={!passwordSubmitting}
        destroyOnHidden
      >
        <Typography.Paragraph type="secondary" style={{ marginBottom: 16 }}>
          修改后，其他设备上的登录会话会被强制下线，当前会话会保留。
        </Typography.Paragraph>
        <Form form={passwordForm} layout="vertical" requiredMark={false}>
          <Form.Item
            label="当前密码"
            name="current_password"
            rules={[{ required: true, message: "请输入当前密码" }]}
          >
            <Input.Password autoComplete="current-password" placeholder="请输入当前密码" />
          </Form.Item>
          <Form.Item
            label="新密码"
            name="new_password"
            rules={[
              { required: true, message: "请输入新密码" },
              { min: 8, message: "新密码至少需要 8 个字符" },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue("current_password") !== value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(new Error("新密码不能与当前密码相同"));
                },
              }),
            ]}
          >
            <Input.Password autoComplete="new-password" placeholder="请输入新密码" />
          </Form.Item>
          <Form.Item
            label="确认新密码"
            name="confirm_new_password"
            dependencies={["new_password"]}
            rules={[
              { required: true, message: "请再次输入新密码" },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue("new_password") === value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(new Error("两次输入的新密码不一致"));
                },
              }),
            ]}
          >
            <Input.Password autoComplete="new-password" placeholder="请再次输入新密码" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
