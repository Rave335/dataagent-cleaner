import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { Button, Card, Form, Input, Result, Space, Tabs, Typography, message } from "antd";
import { useMutation } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";

import { login } from "@/services/api/auth";
import { useAuthStore } from "@/stores/auth";
import { getErrorMessage } from "@/utils/errors";

interface LoginValues {
  username: string;
  password: string;
}

export function LoginPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const setSession = useAuthStore((state) => state.setSession);

  const loginMutation = useMutation({
    mutationFn: ({ username, password }: LoginValues) => login(username, password),
    onSuccess: (payload) => {
      setSession(payload);
      message.success("登录成功");
      navigate(searchParams.get("redirect") || "/", { replace: true });
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  return (
    <div className="login-page">
      <div className="login-page-panel">
        <Space direction="vertical" size={24} style={{ width: "100%" }}>
          <div>
            <Typography.Title level={2} style={{ marginBottom: 8 }}>
              DataAgent 前端控制台
            </Typography.Title>
            <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
              面向多 Agent 数据清洗场景的管理入口，覆盖数据源、规则、任务与知识沉淀。
            </Typography.Paragraph>
          </div>
          <Tabs
            items={[
              {
                key: "login",
                label: "登录",
                children: (
                  <Card bordered={false} className="login-card">
                    <Form<LoginValues>
                      layout="vertical"
                      initialValues={{
                        username: "admin",
                        password: "admin123"
                      }}
                      onFinish={(values) => loginMutation.mutate(values)}
                    >
                      <Form.Item label="用户名" name="username" rules={[{ required: true, message: "请输入用户名" }]}>
                        <Input prefix={<UserOutlined />} placeholder="admin" />
                      </Form.Item>
                      <Form.Item label="密码" name="password" rules={[{ required: true, message: "请输入密码" }]}>
                        <Input.Password prefix={<LockOutlined />} placeholder="请输入密码" />
                      </Form.Item>
                      <Button
                        type="primary"
                        htmlType="submit"
                        block
                        size="large"
                        loading={loginMutation.isPending}
                      >
                        登录控制台
                      </Button>
                    </Form>
                    <Typography.Paragraph type="secondary" style={{ marginTop: 16, marginBottom: 0 }}>
                      当前默认演示账号来自后端环境变量。首次本地联调可直接尝试 `admin / admin123`。
                    </Typography.Paragraph>
                  </Card>
                )
              },
              {
                key: "register",
                label: "注册",
                children: (
                  <Card bordered={false} className="login-card">
                    <Result
                      status="info"
                      title="注册入口待后端开放"
                      subTitle="当前后端仅提供 JWT 登录、刷新与登出接口。用户注册、角色管理和审批流后续统一接入。"
                    />
                  </Card>
                )
              }
            ]}
          />
        </Space>
      </div>
    </div>
  );
}
