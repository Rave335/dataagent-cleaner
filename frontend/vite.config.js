import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
    plugins: [react()],
    build: {
        rollupOptions: {
            output: {
                manualChunks: function (id) {
                    if (!id.includes("node_modules")) {
                        return undefined;
                    }
                    if (id.includes("@monaco-editor") || id.includes("monaco-editor")) {
                        return "monaco";
                    }
                    if (id.includes("echarts") || id.includes("echarts-for-react")) {
                        return "charts";
                    }
                    if (id.includes("antd") || id.includes("@ant-design")) {
                        return "antd";
                    }
                    if (id.includes("react-router-dom") || id.includes("@tanstack") || id.includes("axios") || id.includes("zustand")) {
                        return "app-vendor";
                    }
                    return undefined;
                }
            }
        }
    },
    server: {
        host: "0.0.0.0",
        port: 5173,
        proxy: {
            "/api": {
                target: process.env.VITE_PROXY_TARGET || "http://127.0.0.1:8200",
                changeOrigin: true,
                rewrite: function (path) { return path.replace(/^\/api/, ""); }
            }
        }
    },
    resolve: {
        alias: {
            "@": "/src"
        }
    }
});
