import { useEffect, useRef } from "react";
import rough from "roughjs";

interface SketchBorderProps {
  /** Padding inside the container where the sketch border is drawn */
  padding?: number;
  /** Stroke color for the sketch */
  strokeColor?: string;
  /** Stroke width */
  strokeWidth?: number;
  /** Roughness level (0 = smooth, higher = more sketchy) */
  roughness?: number;
  /** Bowing level (how much lines curve) */
  bowing?: number;
}

/**
 * SketchBorder - A canvas overlay that draws a hand-drawn sketch border
 * using Rough.js for an authentic pencil/pen stroke effect.
 */
export default function SketchBorder({
  padding = 16,
  strokeColor = "#2D3748",
  strokeWidth = 2.5,
  roughness = 1.8,
  bowing = 1.2,
}: SketchBorderProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container) return;

    // Get container dimensions
    const rect = container.getBoundingClientRect();
    const width = rect.width;
    const height = rect.height;

    // Set canvas size with device pixel ratio for crisp rendering
    const dpr = window.devicePixelRatio || 1;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;

    // Get 2D context and scale for high-DPI
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(dpr, dpr);

    // Clear previous drawing
    ctx.clearRect(0, 0, width, height);

    // Create Rough.js canvas
    const rc = rough.canvas(canvas);

    // Draw the sketchy rectangle with multiple strokes for more authentic look
    const x = padding;
    const y = padding;
    const w = width - padding * 2;
    const h = height - padding * 2;

    // Primary stroke - main sketch border
    rc.rectangle(x, y, w, h, {
      stroke: strokeColor,
      strokeWidth: strokeWidth,
      roughness: roughness,
      bowing: bowing,
      seed: 42, // Fixed seed for consistent rendering
    });

    // Secondary stroke - slightly offset for more hand-drawn feel
    rc.rectangle(x + 1, y - 1, w - 2, h + 1, {
      stroke: strokeColor,
      strokeWidth: strokeWidth * 0.6,
      roughness: roughness * 0.8,
      bowing: bowing * 1.2,
      seed: 123, // Different seed for variation
    });

    // Optional: Add corner accents (small sketchy marks at corners)
    const cornerSize = 12;
    const corners = [
      { x: x, y: y }, // top-left
      { x: x + w, y: y }, // top-right
      { x: x, y: y + h }, // bottom-left
      { x: x + w, y: y + h }, // bottom-right
    ];

    corners.forEach((corner, i) => {
      // Small accent lines at corners
      const dir = i < 2 ? 1 : -1; // direction based on corner
      const hDir = i % 2 === 0 ? 1 : -1;

      rc.line(
        corner.x - hDir * 2,
        corner.y - dir * 2,
        corner.x + hDir * cornerSize,
        corner.y,
        {
          stroke: strokeColor,
          strokeWidth: strokeWidth * 0.8,
          roughness: roughness * 0.6,
          seed: 200 + i,
        }
      );
      rc.line(
        corner.x - hDir * 2,
        corner.y - dir * 2,
        corner.x,
        corner.y + dir * cornerSize,
        {
          stroke: strokeColor,
          strokeWidth: strokeWidth * 0.8,
          roughness: roughness * 0.6,
          seed: 300 + i,
        }
      );
    });
  }, [padding, strokeColor, strokeWidth, roughness, bowing]);

  // Re-draw on window resize
  useEffect(() => {
    const handleResize = () => {
      // Trigger re-render by updating a dependency
      // The main useEffect will re-run due to dependencies
      const canvas = canvasRef.current;
      if (canvas) {
        // Force re-render by dispatching a custom event or using a state
        canvas.dispatchEvent(new Event("resize"));
      }
    };

    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  return (
    <div
      ref={containerRef}
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        zIndex: 5,
      }}
    >
      <canvas
        ref={canvasRef}
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          pointerEvents: "none",
        }}
      />
    </div>
  );
}
