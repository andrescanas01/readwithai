import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Audit the existing pilot clip; never modify it or assume another story has this duration.
const input = process.argv[2];
if (!input) throw new Error("Pass the existing video path.");
const probe = JSON.parse(execFileSync("ffprobe", [
  "-v", "error", "-select_streams", "v:0", "-show_entries",
  "stream=width,height,r_frame_rate,nb_frames,duration", "-of", "json", input,
], { encoding: "utf8" }));
const stream = probe.streams[0];
const [numerator, denominator] = stream.r_frame_rate.split("/").map(Number);
const fps = numerator / denominator;
const frames = Number(stream.nb_frames);
if (!Number.isFinite(fps) || fps <= 0 || !Number.isInteger(frames) || frames < 2) {
  throw new Error("A measured frame rate and frame count are required.");
}
const hold = (frames - 1) / fps;
const timeline = {
  schemaVersion: 1,
  source: input,
  purpose: "Pilot audit only. The live component uses each video's native metadata, not this example's times.",
  width: stream.width, height: stream.height, frames, fps, frameDuration: 1 / fps,
  initialState: "ready",
  states: [{ id: "ready", hold: 0 }, { id: "ended", hold }],
  segments: [{ id: "watch", from: "ready", to: "ended", start: 0, hold,
    endExclusive: frames / fps, curve: { type: "constant", rate: 1 } }],
};
const directory = new URL("../build/", import.meta.url);
mkdirSync(directory, { recursive: true });
writeFileSync(new URL("timeline.json", directory), `${JSON.stringify(timeline, null, 2)}\n`);
process.stdout.write(`Audited ${frames} frames at ${fps} fps into ${fileURLToPath(directory)}\n`);
