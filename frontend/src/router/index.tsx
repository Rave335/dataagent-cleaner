import { Result, Spin } from "antd";
import type { ReactNode } from "react";
import { Suspense, lazy } from "react";
import { Navigate, Outlet, useLocation, useRoutes } from "react-router-dom";

import { ConsoleLayout } from "@/layouts/ConsoleLayout";
import { useAuthStore } from "@/stores/auth";

const DashboardPage = lazy(() => import("@/pages/DashboardPage").then((module) => ({ default: module.DashboardPage })));
const DataSourcesPage = lazy(() => import("@/pages/DataSourcesPage").then((module) => ({ default: module.DataSourcesPage })));
const KnowledgeGraphPage = lazy(() => import("@/pages/KnowledgeGraphPage").then((module) => ({ default: module.KnowledgeGraphPage })));
const LoginPage = lazy(() => import("@/pages/LoginPage").then((module) => ({ default: module.LoginPage })));
const NotFoundPage = lazy(() => import("@/pages/NotFoundPage").then((module) => ({ default: module.NotFoundPage })));
const AuditLogsPage = lazy(() => import("@/pages/AuditLogsPage").then((module) => ({ default: module.AuditLogsPage })));
const RuleMarketPage = lazy(() => import("@/pages/RuleMarketPage").then((module) => ({ default: module.RuleMarketPage })));
const RulesPage = lazy(() => import("@/pages/RulesPage").then((module) => ({ default: module.RulesPage })));
const SettingsPage = lazy(() => import("@/pages/SettingsPage").then((module) => ({ default: module.SettingsPage })));
const RolesPage = lazy(() => import("@/pages/RolesPage").then((module) => ({ default: module.RolesPage })));
const TaskDetailPage = lazy(() => import("@/pages/TaskDetailPage").then((module) => ({ default: module.TaskDetailPage })));
const TasksPage = lazy(() => import("@/pages/TasksPage").then((module) => ({ default: module.TasksPage })));
const UploadPreviewPage = lazy(() => import("@/pages/UploadPreviewPage").then((module) => ({ default: module.UploadPreviewPage })));
const UsersPage = lazy(() => import("@/pages/UsersPage").then((module) => ({ default: module.UsersPage })));

function RouteFallback() {
  return (
    <div className="route-loading">
      <Spin size="large" tip="页面加载中..." />
    </div>
  );
}

function withSuspense(element: ReactNode) {
  return <Suspense fallback={<RouteFallback />}>{element}</Suspense>;
}

function RequireAuth() {
  const accessToken = useAuthStore((state) => state.accessToken);
  const location = useLocation();

  if (!accessToken) {
    const redirect = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?redirect=${redirect}`} replace />;
  }

  return <Outlet />;
}

function RequireAdmin() {
  const role = useAuthStore((state) => state.role);

  if (role !== "admin") {
    return <Navigate to="/403" replace />;
  }

  return <Outlet />;
}

function RequireNotOperator() {
  const role = useAuthStore((state) => state.role);

  if (role === "operator") {
    return <Navigate to="/403" replace />;
  }

  return <Outlet />;
}

function RedirectIfAuthed() {
  const accessToken = useAuthStore((state) => state.accessToken);

  if (accessToken) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}

function UnauthorizedFallback() {
  return (
    <Result
      status="403"
      title="访问受限"
      subTitle="当前账号没有对应后端权限。前端页面仍可访问，但接口能力仍以 JWT 和细粒度权限控制为准。"
    />
  );
}

export function AppRouter() {
  return useRoutes([
    {
      element: <RedirectIfAuthed />,
      children: [
        {
          path: "/login",
          element: withSuspense(<LoginPage />),
        },
      ],
    },
    {
      element: <RequireAuth />,
      children: [
        {
          element: <ConsoleLayout />,
          children: [
            { index: true, element: withSuspense(<DashboardPage />) },
            { path: "data-sources", element: withSuspense(<DataSourcesPage />) },
            { path: "cleaning/upload", element: withSuspense(<UploadPreviewPage />) },
            { path: "tasks", element: withSuspense(<TasksPage />) },
            { path: "tasks/:taskId", element: withSuspense(<TaskDetailPage />) },
            { path: "rules", element: withSuspense(<RulesPage />) },
            { path: "rule-market", element: withSuspense(<RuleMarketPage />) },
            { path: "knowledge-graph", element: withSuspense(<KnowledgeGraphPage />) },
            { path: "settings", element: withSuspense(<SettingsPage />) },
            {
              element: <RequireAdmin />,
              children: [
                { path: "users", element: withSuspense(<UsersPage />) },
                { path: "roles", element: withSuspense(<RolesPage />) },
              ],
            },
            {
              element: <RequireNotOperator />,
              children: [
                { path: "audits", element: withSuspense(<AuditLogsPage />) },
              ],
            },
            { path: "403", element: <UnauthorizedFallback /> },
            { path: "*", element: withSuspense(<NotFoundPage />) },
          ],
        },
      ],
    },
  ]);
}
