import { useEffect, useRef } from "react";

export function useStorybookMotionSurface() {
  const surfaceRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const surface = surfaceRef.current;
    if (!surface) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (reducedMotion.matches) {
      surface.dataset.motionActive = "false";
      return;
    }

    let frameId: number | null = null;
    let pointerPosition = "50% 50%";
    let isIntersecting = true;

    const renderPointer = () => {
      surface.style.setProperty("--sq-pointer-position", pointerPosition);
      frameId = null;
    };

    const schedulePointer = (position: string) => {
      pointerPosition = position;
      if (frameId === null) {
        frameId = window.requestAnimationFrame(renderPointer);
      }
    };

    const handlePointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const bounds = surface.getBoundingClientRect();
      if (bounds.width === 0 || bounds.height === 0) return;
      const x = Math.min(100, Math.max(0, ((event.clientX - bounds.left) / bounds.width) * 100));
      const y = Math.min(100, Math.max(0, ((event.clientY - bounds.top) / bounds.height) * 100));
      schedulePointer(`${x.toFixed(2)}% ${y.toFixed(2)}%`);
    };

    const resetPointer = () => schedulePointer("50% 50%");
    const syncPlaybackState = () => {
      surface.dataset.motionActive = isIntersecting && document.visibilityState === "visible" ? "true" : "false";
    };
    const visibilityObserver = typeof IntersectionObserver === "undefined"
      ? null
      : new IntersectionObserver(([entry]) => {
          isIntersecting = entry?.isIntersecting ?? false;
          syncPlaybackState();
        }, { threshold: 0.08 });

    if (visibilityObserver) {
      visibilityObserver.observe(surface);
    } else {
      syncPlaybackState();
    }

    surface.addEventListener("pointermove", handlePointerMove, { passive: true });
    surface.addEventListener("pointerleave", resetPointer, { passive: true });
    document.addEventListener("visibilitychange", syncPlaybackState);

    return () => {
      if (frameId !== null) window.cancelAnimationFrame(frameId);
      visibilityObserver?.disconnect();
      surface.removeEventListener("pointermove", handlePointerMove);
      surface.removeEventListener("pointerleave", resetPointer);
      document.removeEventListener("visibilitychange", syncPlaybackState);
    };
  }, []);

  return surfaceRef;
}
