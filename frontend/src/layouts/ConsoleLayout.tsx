import {
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  UserOutlined
} from "@ant-design/icons";
import { Avatar, Button, Dropdown, Layout, Menu, Space, Typography, message } from "antd";
import { useMemo, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { NAVIGATION_ITEMS } from "@/constants/navigation";
import { logout } from "@/services/api/auth";
import { useAuthStore } from "@/stores/auth";

const { Header, Sider, Content } = Layout;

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
    label: <Link to={item.path}>{item.label}</Link>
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
            <div>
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
          <Space>
            <Button
              type="text"
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => setCollapsed((value) => !value)}
            />
            <div>
              <Typography.Text strong>企业数据清洗控制台</Typography.Text>
              <br />
              <Typography.Text type="secondary">LangGraph + Rules + GraphRAG</Typography.Text>
            </div>
          </Space>
          <Dropdown
            menu={{
              items: [
                {
                  key: "logout",
                  icon: <LogoutOutlined />,
                  label: "退出登录",
                  onClick: handleLogout
                }
              ]
            }}
            trigger={["click"]}
          >
            <Button type="text">
              <Space>
                <Avatar icon={<UserOutlined />} />
                <span>{username || "未登录"}</span>
                <Typography.Text type="secondary">{role || "viewer"}</Typography.Text>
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
