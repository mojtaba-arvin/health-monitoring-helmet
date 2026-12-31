import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react'
import { cdnImage } from '@/lib/images'
import type { Point } from './scenario'

const W = 1500
const H = 1000

export type Camera = Point & {
  /** 1 fits the whole site in the frame. */
  zoom: number
  /** Where in the frame the point should land, 0 to 1. */
  anchorX?: number
  anchorY?: number
}

const clamp = (v: number, min: number, max: number) =>
  Math.min(max, Math.max(min, v))

/**
 * The photorealistic 3D site with a moving camera. Children are positioned
 * with `place()` and stay glued to the building at every zoom level.
 * `overlay` draws SVG in site coordinates; `px` is one screen pixel in them.
 */
export function SiteView({
  camera,
  overlay,
  children,
  widths,
  sizes,
}: {
  camera: Camera
  overlay: (px: number) => ReactNode
  children?: ReactNode
  widths: number[]
  sizes: string
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [frame, setFrame] = useState<{ w: number; h: number } | null>(null)

  useEffect(() => {
    const node = ref.current
    if (!node) return
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return
      const { width, height } = entry.contentRect
      setFrame({ w: width, h: height })
    })
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  let style: CSSProperties = { inset: 0 }
  let px = 1.5
  if (frame && frame.w > 0) {
    const worldW = Math.max(frame.w, (frame.h * W) / H)
    const worldH = (worldW * H) / W
    const unit = (worldW * camera.zoom) / W
    const x = clamp(
      (camera.anchorX ?? 0.5) * frame.w - camera.x * unit,
      frame.w - worldW * camera.zoom,
      0,
    )
    const y = clamp(
      (camera.anchorY ?? 0.5) * frame.h - camera.y * unit,
      frame.h - worldH * camera.zoom,
      0,
    )
    px = 1 / unit
    style = {
      width: worldW,
      height: worldH,
      transform: `translate(${x}px, ${y}px) scale(${camera.zoom})`,
      ['--unzoom' as string]: 1 / camera.zoom,
    }
  }

  return (
    <div className="site" ref={ref} dir="ltr">
      <div className="site-world" style={style}>
        {(['day', 'night'] as const).map((time) => (
          <img
            key={time}
            className={`site-photo only-${time}`}
            src={cdnImage(`/img/site-${time}.jpg`, widths[0] ?? 1400)}
            srcSet={widths
              .map((w) => `${cdnImage(`/img/site-${time}.jpg`, w)} ${w}w`)
              .join(', ')}
            sizes={sizes}
            alt=""
            loading="lazy"
            decoding="async"
          />
        ))}
        <svg className="site-overlay" viewBox={`0 0 ${W} ${H}`}>
          {overlay(px)}
        </svg>
        {children}
      </div>
    </div>
  )
}

/** CSS position of a site coordinate inside the world. */
export const place = (p: Point): CSSProperties => ({
  left: `${(p.x / W) * 100}%`,
  top: `${(p.y / H) * 100}%`,
})
