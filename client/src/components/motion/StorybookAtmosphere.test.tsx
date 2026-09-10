// @vitest-environment jsdom

import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useStorybookMotionSurface } from "./useStorybookMotionSurface";

function MotionSurface() {
  const ref = useStorybookMotionSurface();
  return <section ref={ref} data-testid="motion-surface" />;
}

function installMotionPreference(matches: boolean) {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({
    matches,
    media: "(prefers-reduced-motion: reduce)",
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
}

function pointerMove(x: number, y: number) {
  const event = new MouseEvent("pointermove", { bubbles: true, clientX: x, clientY: y });
  Object.defineProperty(event, "pointerType", { value: "mouse" });
  return event;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("useStorybookMotionSurface", () => {
  it("coalesces rapid pointer input into one frame and renders only the latest position", () => {
    installMotionPreference(false);
    const scheduledFrames: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      scheduledFrames.push(callback);
      return scheduledFrames.length;
    });

    const { getByTestId } = render(<MotionSurface />);
    const surface = getByTestId("motion-surface");
    vi.spyOn(surface, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      top: 0,
      left: 0,
      right: 200,
      bottom: 100,
      width: 200,
      height: 100,
      toJSON: () => ({}),
    });

    surface.dispatchEvent(pointerMove(30, 20));
    surface.dispatchEvent(pointerMove(150, 60));

    expect(scheduledFrames).toHaveLength(1);
    expect(surface.style.getPropertyValue("--sq-pointer-position")).toBe("");

    scheduledFrames[0](0);
    expect(surface.style.getPropertyValue("--sq-pointer-position")).toBe("75.00% 60.00%");
  });

  it("keeps the static state and avoids pointer work when reduced motion is requested", () => {
    installMotionPreference(true);
    const requestFrame = vi.spyOn(window, "requestAnimationFrame");
    const { getByTestId } = render(<MotionSurface />);
    const surface = getByTestId("motion-surface");

    surface.dispatchEvent(pointerMove(80, 40));

    expect(surface.dataset.motionActive).toBe("false");
    expect(surface.style.getPropertyValue("--sq-pointer-position")).toBe("");
    expect(requestFrame).not.toHaveBeenCalled();
  });
});
