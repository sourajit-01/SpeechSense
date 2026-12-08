"use client";

import { useEffect, useRef } from "react";

const TAU = Math.PI * 2;
const colors = [5, 22, 45, 91, 159, 199, 245, 284, 322, 354];

function hueAt(progress: number) {
  const value = ((progress % 1 + 1) % 1) * (colors.length - 1);
  const left = Math.floor(value);
  return colors[left] + (colors[left + 1] - colors[left]) * (value - left);
}

export function SignalSculpture() {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const element = canvas.current;
    const brush = element?.getContext("2d");
    if (!element || !brush) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0, height = 0, density = 1;
    let frame = 0, last = 0, phase = 0, visible = false;
    let pointerX = 0, pointerY = 0, tiltX = 0, tiltY = 0;

    function draw() {
      if (!brush || !width || !height) return;
      brush.setTransform(density, 0, 0, density, 0, 0);
      brush.clearRect(0, 0, width, height);
      const cx = width * 0.53;
      const cy = height * 0.49;
      const scale = Math.min(width * 0.29, height * 0.364);
      const xAngle = 0.66 + tiltY * 0.16 + Math.sin(phase) * 0.10;
      const yAngle = -0.32 + tiltX * 0.22;
      const roll = -0.34 + Math.sin(phase * 0.6) * 0.08;
      const sx = Math.sin(xAngle), cxRot = Math.cos(xAngle);
      const sy = Math.sin(yAngle), cyRot = Math.cos(yAngle);
      const sr = Math.sin(roll), cr = Math.cos(roll);
      function project(x: number, y: number, z: number) {
        const py = y * cxRot - z * sx;
        const pitch = y * sx + z * cxRot;
        const px = x * cyRot + pitch * sy;
        const depth = pitch * cyRot - x * sy;
        const perspective = 1 / (1 - depth * 0.19);
        return [cx + (px * cr - py * sr) * scale * perspective,
          cy + (px * sr + py * cr) * scale * perspective, depth];
      }

      const halo = brush.createRadialGradient(cx, cy, 0, cx, cy, scale * 1.7);
      halo.addColorStop(0, "rgba(125, 99, 235, .12)");
      halo.addColorStop(0.62, "rgba(225, 80, 107, .07)");
      halo.addColorStop(1, "rgba(130, 80, 144, 0)");
      brush.fillStyle = halo;
      brush.fillRect(0, 0, width, height);

      const bands = Array.from({ length: 66 }, (_, index) => {
        const u = index / 66 * TAU;
        const sweep = index / 66 + phase * 0.10;
        const spine = 1 + 0.08 * Math.cos(u * 3 - phase);
        const spineZ = 0.18 * Math.sin(u * 2 + phase);
        const thickness = 0.25 + 0.085 * Math.sin(u * 3 + phase)
            + 0.048 * Math.cos(u * 5 - phase);
        const twist = 2 * u - phase * 0.47;
        const depth = project(spine * Math.cos(u), spine * Math.sin(u), spineZ)[2];
        return { u, sweep, spine, spineZ, thickness, twist, depth };
      }).sort((a, b) => a.depth - b.depth);

      brush.lineCap = "round";
      brush.lineJoin = "round";
      for (const band of bands) {
        const points = Array.from({ length: 31 }, (_, i) => {
          const v = i * TAU / 30;
          const radial = band.thickness * Math.cos(v) * Math.cos(band.twist) -
            band.thickness * 0.7 * Math.sin(v) * Math.sin(band.twist);
          const z = band.thickness * Math.cos(v) * Math.sin(band.twist) +
            band.thickness * 0.7 * Math.sin(v) * Math.cos(band.twist);
          return project((band.spine + radial) * Math.cos(band.u),
            (band.spine + radial) * Math.sin(band.u), band.spineZ + z);
        });
        const h = hueAt(band.sweep);
        const yTop = Math.min(...points.map((point) => point[1]));
        const yBottom = Math.max(...points.map((point) => point[1]));
        const glaze = brush.createLinearGradient(0, yTop, 0, yBottom);
        const depth = Math.max(0, Math.min(1, (band.depth + 0.7) / 1.4));
        glaze.addColorStop(0, `hsla(${h}, 96%, 72%, ${0.45 + depth * 0.5})`);
        glaze.addColorStop(0.36, `hsla(${h}, 86%, 58%, ${0.28 + depth * 0.5})`);
        glaze.addColorStop(0.72, `hsla(${h}, 80%, 27%, ${0.28 + depth * 0.42})`);
        glaze.addColorStop(1, `hsla(${h}, 91%, 68%, ${0.43 + depth * 0.43})`);
        brush.beginPath();
        brush.moveTo(points[0][0], points[0][1]);
        for (const point of points.slice(1)) brush.lineTo(point[0], point[1]);
        brush.lineWidth = 0.8 + depth * 1.32;
        brush.strokeStyle = glaze;
        brush.stroke();
      }
    }

    function tick(now: number) {
      if (!visible || document.hidden || motion.matches) { frame = 0; last = 0; return; }
      const delta = last ? Math.min(60, now - last) : 0;
      last = now;
      phase += delta * 0.00036;
      tiltX += (pointerX - tiltX) * 0.09;
      tiltY += (pointerY - tiltY) * 0.09;
      draw();
      frame = requestAnimationFrame(tick);
    }
    function wake() {
      if (motion.matches) { tiltX = 0; tiltY = 0; draw(); }
      else if (!frame && visible && !document.hidden) frame = requestAnimationFrame(tick);
    }
    function size() {
      if (!element) return;
      width = element.clientWidth; height = element.clientHeight;
      density = Math.min(1.75, window.devicePixelRatio || 1);
      element.width = Math.ceil(width * density); element.height = Math.ceil(height * density);
      draw();
    }
    function follow(event: PointerEvent) {
      const rect = element!.getBoundingClientRect();
      pointerX = (event.clientX - rect.left) / rect.width * 2 - 1;
      pointerY = (event.clientY - rect.top) / rect.height * 2 - 1;
    }
    function reset() { pointerX = 0; pointerY = 0; }
    const resize = new ResizeObserver(size);
    resize.observe(element);
    const intersection = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; wake(); });
    intersection.observe(element);
    motion.addEventListener("change", wake);
    element.addEventListener("pointermove", follow, { passive: true });
    element.addEventListener("pointerleave", reset);
    document.addEventListener("visibilitychange", wake);
    size();
    return () => {
      if (frame) cancelAnimationFrame(frame);
      resize.disconnect();
      intersection.disconnect();
      motion.removeEventListener("change", wake);
      element.removeEventListener("pointermove", follow);
      element.removeEventListener("pointerleave", reset);
      document.removeEventListener("visibilitychange", wake);
    };
  }, []);

  return <div className="signal-stage" aria-hidden="true">
    <div className="signal-ring signal-ring-outer" /><div className="signal-ring signal-ring-inner" />
    <canvas ref={canvas} />
  </div>;
}

