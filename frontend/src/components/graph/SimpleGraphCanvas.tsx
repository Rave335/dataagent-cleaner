import { Empty, Typography } from "antd";

export interface GraphNode {
  id: string;
  label: string;
  type: "dataset" | "rule" | "task" | "system";
  x: number;
  y: number;
  description?: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  label?: string;
}

interface SimpleGraphCanvasProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  width?: number;
  height?: number;
}

export function SimpleGraphCanvas({
  nodes,
  edges,
  width = 920,
  height = 420
}: SimpleGraphCanvasProps) {
  if (nodes.length === 0) {
    return <Empty description="暂无可展示节点" />;
  }

  const nodeMap = new Map(nodes.map((node) => [node.id, node]));

  return (
    <div className="graph-canvas" style={{ height }}>
      <svg viewBox={`0 0 ${width} ${height}`} className="graph-canvas-svg" preserveAspectRatio="none">
        {edges.map((edge) => {
          const source = nodeMap.get(edge.source);
          const target = nodeMap.get(edge.target);
          if (!source || !target) {
            return null;
          }
          const centerX = (source.x + target.x) / 2;
          const centerY = (source.y + target.y) / 2;
          return (
            <g key={`${edge.source}-${edge.target}`}>
              <line
                x1={source.x}
                y1={source.y}
                x2={target.x}
                y2={target.y}
                stroke="#94a3b8"
                strokeWidth="2"
                strokeDasharray="4 4"
              />
              {edge.label ? (
                <text x={centerX} y={centerY - 6} textAnchor="middle" className="graph-edge-label">
                  {edge.label}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      {nodes.map((node) => (
        <div
          key={node.id}
          className={`graph-node graph-node-${node.type}`}
          style={{ left: node.x, top: node.y }}
        >
          <Typography.Text strong>{node.label}</Typography.Text>
          {node.description ? (
            <Typography.Text type="secondary" className="graph-node-description">
              {node.description}
            </Typography.Text>
          ) : null}
        </div>
      ))}
    </div>
  );
}
