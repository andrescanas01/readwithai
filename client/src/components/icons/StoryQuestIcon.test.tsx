// @vitest-environment jsdom

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { StoryQuestIcon } from "./StoryQuestIcon";
import { storyQuestIconNames } from "./storyQuestIconCatalog";

afterEach(cleanup);

describe("StoryQuestIcon", () => {
  it("renders a distinct, non-empty custom glyph for every public icon name", () => {
    const { container } = render(
      <div>
        {storyQuestIconNames.map((name) => (
          <StoryQuestIcon key={name} name={name} />
        ))}
      </div>,
    );

    const icons = Array.from(container.querySelectorAll<SVGSVGElement>("svg[data-icon-name]"));
    expect(icons).toHaveLength(storyQuestIconNames.length);

    const glyphSignatures = new Set<string>();
    for (const name of storyQuestIconNames) {
      const icon = container.querySelector<SVGSVGElement>(`svg[data-icon-name="${name}"]`);
      expect(icon, `${name} should render`).not.toBeNull();
      expect(icon?.querySelector("path, circle, ellipse"), `${name} should contain visible geometry`).not.toBeNull();
      expect(icon?.getAttribute("aria-hidden")).toBe("true");
      glyphSignatures.add(icon?.innerHTML ?? "");
    }

    expect(glyphSignatures.size).toBe(storyQuestIconNames.length);
  });

  it("exposes an explicitly meaningful icon to assistive technology", () => {
    render(<StoryQuestIcon name="bookOpen" decorative={false} aria-label="Open word library" />);

    const icon = screen.getByRole("img", { name: "Open word library" });
    expect(icon.hasAttribute("aria-hidden")).toBe(false);
    expect(icon.getAttribute("focusable")).toBe("false");
  });

  it("honors caller sizing and stroke weight for metadata and feature contexts", () => {
    const { container } = render(<StoryQuestIcon name="clock" size={14} strokeWidth={2.1} />);
    const icon = container.querySelector("svg");

    expect(icon?.getAttribute("width")).toBe("14");
    expect(icon?.getAttribute("height")).toBe("14");
    expect(icon?.getAttribute("stroke-width")).toBe("2.1");
  });
});
