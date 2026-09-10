import { useEffect } from "react";

export function useManualWordAdvance(enabled: boolean, advance: () => void): void {
  useEffect(() => {
    if (!enabled) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (
        (event.key !== " " && event.key !== "ArrowRight")
        || event.defaultPrevented
        || event.isComposing
        || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey
      ) return;

      const target = event.target;
      if (target instanceof Element && target.closest(
        'input, textarea, select, button, a[href], audio, video, '
        + '[contenteditable]:not([contenteditable="false"]), '
        + '[role="textbox"], [role="slider"], [role="combobox"], [role="button"], [role="dialog"]',
      )) return;

      event.preventDefault();
      if (!event.repeat) advance();
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [enabled, advance]);
}
