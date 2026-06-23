import {
  ApartmentOutlined,
  ClusterOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  SettingOutlined,
  UploadOutlined
} from "@ant-design/icons";
import type { ReactNode } from "react";

export interface NavigationItem {
  key: string;
  label: string;
  path: string;
  icon: ReactNode;
}

export const NAVIGATION_ITEMS: NavigationItem[] = [
  {
    key: "dashboard",
    label: "工作台",
    path: "/",
    icon: <DashboardOutlined />
  },
  {
    key: "data-sources",
    label: "数据源管理",
    path: "/data-sources",
    icon: <DatabaseOutlined />
  },
  {
    key: "upload-preview",
    label: "上传与预览",
    path: "/cleaning/upload",
    icon: <UploadOutlined />
  },
  {
    key: "tasks",
    label: "任务列表",
    path: "/tasks",
    icon: <FileSearchOutlined />
  },
  {
    key: "rules",
    label: "规则管理",
    path: "/rules",
    icon: <FileTextOutlined />
  },
  {
    key: "rule-market",
    label: "规则模板",
    path: "/rule-market",
    icon: <ApartmentOutlined />
  },
  {
    key: "knowledge-graph",
    label: "知识图谱",
    path: "/knowledge-graph",
    icon: <ClusterOutlined />
  },
  {
    key: "settings",
    label: "系统设置",
    path: "/settings",
    icon: <SettingOutlined />
  }
];
