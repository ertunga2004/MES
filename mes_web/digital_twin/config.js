export const LINE_CONFIG = Object.freeze({ capacity: 10, conveyorMs: 15000, movingMs:12000, sensorWaitMs:3000, pickupMs:2000, spacing:.45, robotCycleMs: 8000,
  hopperX: 5.55, sensorX: -3.25, pickupX: -4.05,
  robotDropMs: 5000, robotReleaseMs: 6000 });

export function workingTime(wallMs, pauses = []) {
  return wallMs - pauses.reduce((sum,pause) => sum + Math.max(0, Math.min(wallMs,pause.end)-pause.start),0);
}
export function wallTime(activeMs, pauses = []) {
  let wall = activeMs;
  for (const pause of pauses) {
    if (wall >= pause.start) wall += pause.end-pause.start;
    else break;
  }
  return wall;
}

export function demoGiyotinStroke(at, start, end, pauses) {
  const firstCycleAt = start + 2000;
  if (at < firstCycleAt) return null;

  const cycleMs = 3200;
  const intervalMs = 8000;
  const cycleStart = firstCycleAt + Math.floor((at - firstCycleAt) / intervalMs) * intervalMs;
  const cycleEnd = cycleStart + cycleMs;
  if (at >= cycleEnd || cycleEnd > end || pauses.some(pause => pause.start < cycleEnd && pause.end > cycleStart)) {
    return null;
  }

  const progress = (at - cycleStart) / cycleMs;
  return 1 - Math.abs(2 * progress - 1);
}
