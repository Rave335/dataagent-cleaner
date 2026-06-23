import { App as AntdApp, ConfigProvider, theme } from "antd";

import { AppRouter } from "./router";

export default function App() {
  return (
    <ConfigProvider
      theme={{
        algorithm: theme.defaultAlgorithm,
        token: {
          colorPrimary: "#2563eb",
          borderRadius: 12,
          colorBgLayout: "#f5f7fb",
          colorText: "#111827",
          fontSize: 14
        }
      }}
    >
      <AntdApp>
        <AppRouter />
      </AntdApp>
    </ConfigProvider>
  );
}
