import type { SVGProps } from "react";
import type { StoryQuestIconName } from "./storyQuestIconCatalog";

export type { StoryQuestIconName } from "./storyQuestIconCatalog";

type StoryQuestIconProps = Omit<SVGProps<SVGSVGElement>, "name" | "width" | "height"> & {
  name: StoryQuestIconName;
  decorative?: boolean;
  size?: number | string;
};

function StoryQuestGlyph({ name }: { name: StoryQuestIconName }) {
  switch (name) {
    case "home":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--home">
          <path className="sq-icon__wash" d="M3.4 10.6 12 3.5l8.6 7.1v9.1H3.4Z" />
          <path className="sq-icon__page sq-icon__page--left" d="M3.4 10.6c3.2-1.1 6-.5 8.6 1.8V4.1L3.4 10.6Z" />
          <path className="sq-icon__page sq-icon__page--right" d="M20.6 10.6c-3.2-1.1-6-.5-8.6 1.8V4.1l8.6 6.5Z" />
          <path d="M4.1 10.9v8.6h15.8v-8.6M9.3 19.5v-4.7h5.4v4.7" />
          <path className="sq-icon__accent" d="m17.7 5.1.5 1.1 1.1.5-1.1.5-.5 1.1-.5-1.1-1.1-.5 1.1-.5.5-1.1Z" />
        </g>
      );
    case "journey":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--journey">
          <path className="sq-icon__wash" d="m3.4 5.2 5-1.7 7.1 1.8 5.1-1.7v15.2l-5.1 1.7-7.1-1.8-5 1.7Z" />
          <path d="M8.4 3.5v15.2m7.1-13.4v15.2" />
          <path className="sq-icon__route" d="M5.2 15.8c2.4-4.7 4.8 1.5 7.1-3.2 1.2-2.4 2.2-3.5 4.7-3.3" />
          <circle className="sq-icon__accent" cx="5.2" cy="15.8" r="1.15" />
          <path className="sq-icon__spark" d="m18 6.6.55 1.1 1.2.2-.86.85.2 1.2-1.09-.55-1.08.55.2-1.2-.87-.85 1.2-.2L18 6.6Z" />
        </g>
      );
    case "bookOpen":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--book">
          <path className="sq-icon__wash" d="M2.9 5.2c3.8-.9 6.8-.1 9.1 2.4 2.3-2.5 5.3-3.3 9.1-2.4v13.4c-3.6-.8-6.6 0-9.1 2.1-2.5-2.1-5.5-2.9-9.1-2.1Z" />
          <path className="sq-icon__page sq-icon__page--left" d="M3.2 5.4c3.7-.8 6.6 0 8.8 2.4v12.5c-2.5-2-5.4-2.7-8.8-1.9Z" />
          <path className="sq-icon__page sq-icon__page--right" d="M20.8 5.4c-3.7-.8-6.6 0-8.8 2.4v12.5c2.5-2 5.4-2.7 8.8-1.9Z" />
          <path d="M12 7.8v12.5" />
          <path className="sq-icon__accent" d="m16.7 8.1.6 1.2 1.3.6-1.3.6-.6 1.3-.6-1.3-1.3-.6 1.3-.6.6-1.2Z" />
        </g>
      );
    case "star":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--star">
          <ellipse className="sq-icon__orbit" cx="12" cy="12" rx="9.4" ry="5.7" transform="rotate(-18 12 12)" />
          <path className="sq-icon__wash sq-icon__star-body" d="m12 3.1 2.1 5 5.3.5-4 3.6 1.2 5.2-4.6-2.8-4.6 2.8 1.2-5.2-4-3.6 5.3-.5Z" />
          <path className="sq-icon__accent sq-icon__spark" d="m19.7 3.4.45.95 1 .45-1 .45-.45.95-.45-.95-1-.45 1-.45.45-.95Z" />
        </g>
      );
    case "sparkles":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--sparkles">
          <path className="sq-icon__wash sq-icon__spark sq-icon__spark--main" d="M9 2.7c.7 3.8 2.5 5.8 5.7 6.3-3.2.7-5 2.7-5.7 6.5C8.3 11.7 6.5 9.7 3.3 9 6.5 8.5 8.3 6.5 9 2.7Z" />
          <path className="sq-icon__accent sq-icon__spark sq-icon__spark--small" d="M17.6 12.4c.45 2.5 1.6 3.8 3.7 4.2-2.1.4-3.25 1.8-3.7 4.3-.45-2.5-1.6-3.9-3.7-4.3 2.1-.4 3.25-1.7 3.7-4.2Z" />
          <circle className="sq-icon__dot" cx="18.3" cy="5.4" r="1.05" />
        </g>
      );
    case "wand":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--wand">
          <path className="sq-icon__wash sq-icon__feather" d="M19.9 3.2c-5.4.15-9.5 2.1-11.6 5.7-1.3 2.1-1.1 4.4-.4 6.1 1.7.4 3.9.2 5.8-1.2 3.2-2.4 5.2-5.9 6.2-10.6Z" />
          <path className="sq-icon__quill" d="M19.4 3.8 5.1 20.4m3.2-5.2c2.5-1.5 4.6-3.7 6.2-6.4M9 9.2l4.3.1" />
          <path className="sq-icon__accent sq-icon__spark" d="m19.5 14.1.55 1.2 1.2.55-1.2.55-.55 1.2-.55-1.2-1.2-.55 1.2-.55.55-1.2Z" />
          <circle className="sq-icon__dot" cx="4.5" cy="6" r="1" />
        </g>
      );
    case "shield":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--shield">
          <path className="sq-icon__wash" d="M12 2.8 20 6v5.9c0 5.2-3.2 9.1-8 11.1-4.8-2-8-5.9-8-11.1V6Z" />
          <path d="M12 2.8 20 6v5.9c0 5.2-3.2 9.1-8 11.1-4.8-2-8-5.9-8-11.1V6Z" />
          <path className="sq-icon__accent sq-icon__crest" d="m12 7 1.45 2.95 3.25.47-2.35 2.3.56 3.24L12 14.43l-2.91 1.53.56-3.24-2.35-2.3 3.25-.47Z" />
        </g>
      );
    case "userPlus":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--user-plus">
          <path className="sq-icon__wash" d="M3.3 20c.6-4 3-6.1 6.6-6.1s6 2.1 6.6 6.1Z" />
          <circle className="sq-icon__face" cx="9.9" cy="7.6" r="4" />
          <path d="M3.3 20c.6-4 3-6.1 6.6-6.1s6 2.1 6.6 6.1M9.9 11.6a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z" />
          <path className="sq-icon__accent sq-icon__plus" d="M19 8.2v6.4m-3.2-3.2h6.4" />
          <path className="sq-icon__spark" d="m19 3 .35.75.8.35-.8.35-.35.8-.35-.8-.8-.35.8-.35L19 3Z" />
        </g>
      );
    case "settings":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--settings">
          <path className="sq-icon__wash sq-icon__compass" d="m12 2.8 2.1 3 3.6-.6.6 3.6 3 2.1-2.1 3 .6 3.6-3.6.6-2.1 3-3-2.1-3.6.6-.6-3.6-3-2.1 2.1-3-.6-3.6 3.6-.6Z" />
          <circle cx="12" cy="12" r="4.15" />
          <path className="sq-icon__accent sq-icon__needle" d="m14.1 8.3-1.2 4.6-4.6 1.2 1.2-4.6Z" />
        </g>
      );
    case "calendarDays":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--calendar">
          <path className="sq-icon__wash" d="M3.4 5.5h17.2v15H3.4Z" />
          <path d="M3.4 9.1h17.2M7 3.5v4m10-4v4M3.4 5.5h17.2v15H3.4Z" />
          <path className="sq-icon__accent sq-icon__bookmark" d="M14.4 12h3.2v5.5L16 16.4l-1.6 1.1Z" />
          <circle className="sq-icon__dot" cx="7.4" cy="13" r="1" />
        </g>
      );
    case "clock":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--clock">
          <path className="sq-icon__wash" d="M12 2.8a9.2 9.2 0 1 1 0 18.4 9.2 9.2 0 0 1 0-18.4Z" />
          <path d="M12 6.2v6l4 2.3" />
          <path className="sq-icon__accent sq-icon__spark" d="m18.4 4 .4.85.9.4-.9.4-.4.9-.4-.9-.9-.4.9-.4.4-.85Z" />
        </g>
      );
    case "checkCircle":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--check">
          <path className="sq-icon__wash" d="M12 2.9a9.1 9.1 0 1 1 0 18.2 9.1 9.1 0 0 1 0-18.2Z" />
          <path className="sq-icon__check" d="m7.3 12.2 3.1 3.1 6.5-7" />
          <path className="sq-icon__accent sq-icon__leaf" d="M16.6 5.1c1.8-.6 3.1-.3 4 .7-.9 1.6-2.3 2.4-4.2 2.2" />
        </g>
      );
    case "draft":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--draft">
          <path className="sq-icon__wash sq-icon__inkwell" d="M4.1 13.2h10.1l1.3 7.1H2.8Z" />
          <path d="M5.2 10.5h7.9l1.1 2.7H4.1Zm-2.4 9.8h12.7l-1.3-7.1H4.1Z" />
          <path className="sq-icon__accent sq-icon__feather" d="M20.9 3.1c-4.5.1-7.6 1.8-9.4 5.1-.7 1.3-.8 2.4-.6 3.4 1.1.2 2.3-.1 3.6-.9 3-2 5.1-4.5 6.4-7.6Z" />
          <path className="sq-icon__quill" d="M19.9 4 9.3 16.1" />
        </g>
      );
    case "target":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--target">
          <circle className="sq-icon__wash" cx="11" cy="13" r="8.2" />
          <circle cx="11" cy="13" r="4.4" />
          <circle className="sq-icon__accent" cx="11" cy="13" r="1.4" />
          <path className="sq-icon__arrow" d="m13 11 7.6-7.6m-4.1.2h4v4" />
        </g>
      );
    case "trophy":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--trophy">
          <path className="sq-icon__wash" d="M6.2 3.6h11.6v5.1c0 3.9-2.3 6.2-5.8 6.2S6.2 12.6 6.2 8.7Z" />
          <path d="M6.2 5.2H3.4v2.2c0 2.4 1.6 4 4.1 4.3m10.3-6.5h2.8v2.2c0 2.4-1.6 4-4.1 4.3M12 14.9v4.2m-4 1.3h8" />
          <path className="sq-icon__accent sq-icon__crest" d="m12 6.1.9 1.8 2 .3-1.45 1.4.35 2-1.8-.94-1.8.94.35-2-1.45-1.4 2-.3Z" />
        </g>
      );
    case "circleArrowRight":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--circle-arrow">
          <circle className="sq-icon__wash" cx="12" cy="12" r="9.1" />
          <path className="sq-icon__arrow" d="M7.6 12h8.8m-3.2-3.3 3.4 3.3-3.4 3.3" />
          <path className="sq-icon__accent sq-icon__spark" d="m17.9 4.2.35.75.8.35-.8.35-.35.8-.35-.8-.8-.35.8-.35.35-.75Z" />
        </g>
      );
    case "arrowRight":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--arrow">
          <path className="sq-icon__ribbon" d="M3.2 12c3.3-3.4 6.5-3.4 9.7 0h6.9" />
          <path className="sq-icon__arrow" d="m16.4 8.5 3.5 3.5-3.5 3.5" />
          <circle className="sq-icon__accent" cx="4" cy="12" r="1.2" />
        </g>
      );
    case "chevronRight":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--chevron-right">
          <path className="sq-icon__wash" d="m8 4.6 7.6 7.4L8 19.4l2.3-7.4Z" />
          <path className="sq-icon__chevron" d="m8.7 5.3 7 6.7-7 6.7" />
        </g>
      );
    case "chevronDown":
      return (
        <g className="sq-icon__glyph sq-icon__glyph--chevron-down">
          <path className="sq-icon__wash" d="m4.6 8 7.4 7.6L19.4 8 12 10.3Z" />
          <path className="sq-icon__chevron" d="m5.3 8.7 6.7 7 6.7-7" />
        </g>
      );
  }
}

export function StoryQuestIcon({
  name,
  decorative = true,
  size = 20,
  strokeWidth = 1.75,
  className,
  ...props
}: StoryQuestIconProps) {
  const iconClassName = className ? `storyquest-icon ${className}` : "storyquest-icon";

  return (
    <svg
      className={iconClassName}
      data-icon-name={name}
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={decorative ? "true" : undefined}
      role={decorative ? undefined : "img"}
      focusable="false"
      {...props}
    >
      <StoryQuestGlyph name={name} />
    </svg>
  );
}
