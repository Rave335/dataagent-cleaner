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

type PositionedGraphNode = GraphNode & {
  renderX: number;
  renderY: number;
};

const NODE_WIDTH = 150;
const NODE_HALF_WIDTH = NODE_WIDTH / 2;
const NODE_HALF_HEIGHT = 56;
const CANVAS_PADDING = 40;

export function SimpleGraphCanvas({
  nodes,
  edges,
  width = 920,
  height = 420,
}: SimpleGraphCanvasProps) {
  if (nodes.length === 0) {
    return <Empty description="暂无可展示节点" />;
  }

  const minX = Math.min(...nodes.map((node) => node.x - NODE_HALF_WIDTH));
  const minY = Math.min(...nodes.map((node) => node.y - NODE_HALF_HEIGHT));
  const offsetX = minX < CANVAS_PADDING ? CANVAS_PADDING - minX : 0;
  const offsetY = minY < CANVAS_PADDING ? CANVAS_PADDING - minY : 0;

  const positionedNodes: PositionedGraphNode[] = nodes.map((node) => ({
    ...node,
    renderX: node.x + offsetX,
    renderY: node.y + offsetY,
  }));

  const canvasWidth = Math.max(
    width,
    Math.max(...positionedNodes.map((node) => node.renderX + NODE_HALF_WIDTH + CANVAS_PADDING)),
  );
  const canvasHeight = Math.max(
    height,
    Math.max(...positionedNodes.map((node) => node.renderY + NODE_HALF_HEIGHT + CANVAS_PADDING)),
  );

  const nodeMap = new Map(positionedNodes.map((node) => [node.id, node]));

  return (
    <div className="graph-canvas" style={{ height: canvasHeight }}>
      <svg
        viewBox={`0 0 ${canvasWidth} ${canvasHeight}`}
        className="graph-canvas-svg"
        preserveAspectRatio="none"
      >
        {edges.map((edge) => {
          const source = nodeMap.get(edge.source);
          const target = nodeMap.get(edge.target);
          if (!source || !target) {
            return null;
          }
          const centerX = (source.renderX + target.renderX) / 2;
          const centerY = (source.renderY + target.renderY) / 2;

          return (
            <g key={`${edge.source}-${edge.target}`}>
              <line
                x1={source.renderX}
                y1={source.renderY}
                x2={target.renderX}
                y2={target.renderY}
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
      {positionedNodes.map((node) => (
        <div
          key={node.id}
          className={`graph-node graph-node-${node.type}`}
          style={{ left: node.renderX, top: node.renderY }}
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
