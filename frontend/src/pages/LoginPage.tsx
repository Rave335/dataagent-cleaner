import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { Button, Card, Form, Input, Select, Tabs, Typography, message } from "antd";
import { useMutation } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";

import { registerUser } from "@/services/api/admin";
import { login } from "@/services/api/auth";
import { useAuthStore } from "@/stores/auth";
import type { UserRegisterRequest } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";

interface LoginValues {
  username: string;
  password: string;
}

interface RegisterValues extends UserRegisterRequest {
  confirm_password: string;
}

const REGISTER_DEFAULT_ROLE: UserRegisterRequest["role"] = "operator";
const REGISTER_ROLE_OPTIONS = [{ label: "操作员（默认）", value: REGISTER_DEFAULT_ROLE }];

function RightPanelAnimation() {
  return (
    <div className="login-hero">
      <div className="login-hero-orb login-hero-orb-a" />
      <div className="login-hero-orb login-hero-orb-b" />
      <div className="login-hero-card login-hero-card-top">
        <span className="login-hero-card-title">GraphRAG</span>
        <span className="login-hero-card-value">知识检索</span>
      </div>
      <div className="login-hero-card login-hero-card-mid">
        <span className="login-hero-card-title">LangGraph</span>
        <span className="login-hero-card-value">多 Agent 编排</span>
      </div>
      <div className="login-hero-card login-hero-card-bottom">
        <span className="login-hero-card-title">Rules</span>
        <span className="login-hero-card-value">清洗规则引擎</span>
      </div>
      <div className="login-hero-cube login-hero-cube-main">
        <span className="login-hero-cube-face login-hero-cube-face-front">DA</span>
        <span className="login-hero-cube-face login-hero-cube-face-back" />
        <span className="login-hero-cube-face login-hero-cube-face-left" />
        <span className="login-hero-cube-face login-hero-cube-face-right" />
        <span className="login-hero-cube-face login-hero-cube-face-top" />
        <span className="login-hero-cube-face login-hero-cube-face-bottom" />
      </div>
      <div className="login-hero-wave" />
    </div>
  );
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
    },
  });

  const registerMutation = useMutation({
    mutationFn: (payload: UserRegisterRequest) => registerUser(payload),
    onSuccess: () => {
      message.success("注册成功，请使用新账号登录");
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    },
  });

  return (
    <div className="login-page">
      <div className="login-page-panel">
        <div className="login-page-shell">
          <section className="login-page-copy">
            <Typography.Title level={2} className="login-page-title">
              多 Agent 数据清洗平台
            </Typography.Title>
            <Typography.Paragraph type="secondary" className="login-page-subtitle">
              面向多 Agent 数据清洗场景的管理入口，覆盖数据源、规则、任务与知识沉淀。
            </Typography.Paragraph>

            <Tabs
              items={[
                {
                  key: "login",
                  label: "登录",
                  children: (
                    <Card bordered={false} className="login-card">
                      <Form<LoginValues>
                        layout="vertical"
                        autoComplete="off"
                        initialValues={{
                          username: "",
                          password: "",
                        }}
                        onFinish={(values) => loginMutation.mutate(values)}
                      >
                        <Form.Item label="用户名" name="username" rules={[{ required: true, message: "请输入用户名" }]}>
                          <Input
                            name="dataagent-login-username"
                            autoComplete="off"
                            prefix={<UserOutlined />}
                            placeholder="请输入用户名"
                          />
                        </Form.Item>
                        <Form.Item label="密码" name="password" rules={[{ required: true, message: "请输入密码" }]}>
                          <Input.Password
                            name="dataagent-login-password"
                            autoComplete="new-password"
                            prefix={<LockOutlined />}
                            placeholder="请输入密码"
                          />
                        </Form.Item>
                        <Button type="primary" htmlType="submit" block size="large" loading={loginMutation.isPending}>
                          登录控制台
                        </Button>
                      </Form>
                      <Typography.Paragraph type="secondary" className="login-card-note">
                        当前这次本地启动默认读取 <code>E:\DataAgent\.env.production.local</code> 中配置的{" "}
                        <code>ADMIN_USERNAME / ADMIN_PASSWORD</code>。如果你改用其他启动方式，请以实际加载的环境文件为准。
                        请不要使用示例环境文件中的占位密码，例如 <code>replace-with-a-random-admin-password</code>。
                      </Typography.Paragraph>
                    </Card>
                  ),
                },
                {
                  key: "register",
                  label: "注册",
                  children: (
                    <Card bordered={false} className="login-card">
                      <Form<RegisterValues>
                        layout="vertical"
                        autoComplete="off"
                        initialValues={{
                          username: "",
                          display_name: "",
                          password: "",
                          confirm_password: "",
                          role: REGISTER_DEFAULT_ROLE,
                        }}
                        onFinish={(values) => {
                          if (values.password !== values.confirm_password) {
                            message.error("两次输入的密码不一致");
                            return;
                          }
                          registerMutation.mutate({
                            username: values.username,
                            password: values.password,
                            role: values.role,
                            display_name: values.display_name,
                          });
                        }}
                      >
                        <Form.Item label="用户名" name="username" rules={[{ required: true, message: "请输入用户名" }]}>
                          <Input
                            name="dataagent-register-username"
                            autoComplete="off"
                            prefix={<UserOutlined />}
                            placeholder="请输入用户名"
                          />
                        </Form.Item>
                        <Form.Item label="显示名" name="display_name">
                          <Input name="dataagent-register-display-name" autoComplete="off" placeholder="可选" />
                        </Form.Item>
                        <Form.Item
                          label="角色（固定）"
                          name="role"
                          rules={[{ required: true, message: "注册角色固定为操作员" }]}
                          extra="新注册账号默认创建为操作员，观察者和管理员由管理员在用户管理中统一调整。"
                        >
                          <Select options={REGISTER_ROLE_OPTIONS} disabled />
                        </Form.Item>
                        <Form.Item
                          label="密码"
                          name="password"
                          rules={[
                            { required: true, message: "请输入密码" },
                            { min: 8, message: "密码至少需要 8 个字符" },
                          ]}
                        >
                          <Input.Password
                            name="dataagent-register-password"
                            autoComplete="new-password"
                            prefix={<LockOutlined />}
                            placeholder="请输入至少 8 个字符的密码"
                          />
                        </Form.Item>
                        <Form.Item
                          label="确认密码"
                          name="confirm_password"
                          rules={[
                            { required: true, message: "请再次输入密码" },
                            { min: 8, message: "确认密码至少需要 8 个字符" },
                          ]}
                        >
                          <Input.Password
                            name="dataagent-register-confirm-password"
                            autoComplete="new-password"
                            prefix={<LockOutlined />}
                            placeholder="请再次输入密码"
                          />
                        </Form.Item>
                        <Button type="primary" htmlType="submit" block size="large" loading={registerMutation.isPending}>
                          注册账号
                        </Button>
                      </Form>
                    </Card>
                  ),
                },
              ]}
            />
          </section>

          <section className="login-page-visual" aria-hidden="true">
            <RightPanelAnimation />
          </section>
        </div>
      </div>
    </div>
  );
}
