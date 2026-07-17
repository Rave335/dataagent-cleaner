import { LogoutOutlined, MenuFoldOutlined, MenuUnfoldOutlined, UserOutlined } from "@ant-design/icons";
import { Avatar, Button, Dropdown, Layout, Menu, Space, Typography, message } from "antd";
import { useMemo, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { NAVIGATION_ITEMS } from "@/constants/navigation";
import { logout } from "@/services/api/auth";
import { useAuthStore } from "@/stores/auth";

const { Header, Sider, Content } = Layout;

const ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  operator: "操作员",
  viewer: "观察者",
};

export function ConsoleLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { username, role, refreshToken, clearSession } = useAuthStore();

  const selectedKeys = useMemo(() => {
    const current = NAVIGATION_ITEMS.find((item) =>
      item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path)
    );
    return current ? [current.key] : [];
  }, [location.pathname]);

  const menuItems = NAVIGATION_ITEMS.map((item) => ({
    key: item.key,
    icon: item.icon,
    label: <Link to={item.path}>{item.label}</Link>,
  }));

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

  return (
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
          <div className="app-brand-mark">DA</div>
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
            menu={{
              items: [
                {
                  key: "logout",
                  icon: <LogoutOutlined />,
                  label: "退出登录",
                  onClick: handleLogout,
                },
              ],
            }}
            trigger={["click"]}
          >
            <Button type="text">
              <Space>
                <Avatar icon={<UserOutlined />} />
                <span>{username || "未登录"}</span>
                <Typography.Text type="secondary">{role ? ROLE_LABELS[role] ?? role : "观察者"}</Typography.Text>
              </Space>
            </Button>
          </Dropdown>
        </Header>
        <Content className="app-content">
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
