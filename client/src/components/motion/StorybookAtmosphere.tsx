import { useId } from "react";

export function StorybookAtmosphere() {
  const gradientId = `sq-story-light-${useId().replace(/:/g, "")}`;

  return (
    <div className="sq-story-atmosphere" aria-hidden="true">
      <div className="sq-story-atmosphere__light" />
      <svg
        className="sq-story-atmosphere__route"
        viewBox="0 0 1200 338"
        preserveAspectRatio="none"
        focusable="false"
      >
        <defs>
          <linearGradient id={gradientId} x1="250" y1="275" x2="1005" y2="118" gradientUnits="userSpaceOnUse">
            <stop stopColor="#8c51f3" stopOpacity="0" />
            <stop offset="0.32" stopColor="#ffe394" stopOpacity="0.9" />
            <stop offset="0.7" stopColor="#fff4c4" stopOpacity="0.8" />
            <stop offset="1" stopColor="#39c8b2" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          className="sq-story-route__halo"
          d="M258 277C390 230 475 287 574 225c92-58 159-31 239-73 73-38 128-42 201-28"
        />
        <path
          className="sq-story-route__ink"
          d="M258 277C390 230 475 287 574 225c92-58 159-31 239-73 73-38 128-42 201-28"
          stroke={`url(#${gradientId})`}
        />
        <g className="sq-story-route__seed sq-story-route__seed--one" transform="translate(476 256)">
          <path d="M0-7C1-2 3-1 8 0 3 1 1 3 0 8-1 3-3 1-8 0-3-1-1-2 0-7Z" />
        </g>
        <g className="sq-story-route__seed sq-story-route__seed--two" transform="translate(733 185)">
          <path d="M0-5C1-2 2-1 6 0 2 1 1 2 0 6-1 2-2 1-6 0-2-1-1-2 0-5Z" />
        </g>
        <circle className="sq-story-route__mote sq-story-route__mote--one" cx="366" cy="251" r="3.2" />
        <circle className="sq-story-route__mote sq-story-route__mote--two" cx="850" cy="145" r="2.6" />
      </svg>
      <span className="sq-story-atmosphere__orb sq-story-atmosphere__orb--one" />
      <span className="sq-story-atmosphere__orb sq-story-atmosphere__orb--two" />
    </div>
  );
}
