// ─────────────────────────────────────────────────────────────
//  Compress raw AI clips for the web and make poster images.
//
//  1. Put the raw downloads (Higgsfield, Runway, anything) in apps/web/media-src/
//     named after the slot: hero.mp4, harvest.mp4, mandi.mp4, sorting.mp4, produce.mp4
//  2. Run:  npm run videos:optimize           (all)
//           npm run videos:optimize -- hero   (one)
//  3. Commit public/media/*.mp4 and *.jpg. media-src/ is git-ignored.
//
//  Needs ffmpeg on your PATH (https://ffmpeg.org/download.html).
//  Output: silent H.264 MP4 with faststart (plays while downloading), ~2–5 MB per 8 s clip,
//  1920 px wide for the hero and 1280 px for the grid, plus a JPEG poster from the first second.
// ─────────────────────────────────────────────────────────────
import fs from 'node:fs/promises'
import path from 'node:path'
import { execFileSync } from 'node:child_process'

const SRC = path.resolve('media-src')
const OUT = path.resolve('public/media')
const WIDTH = { hero: 1920 }          // everything else: 1280
const CRF = Number(process.env.VIDEO_CRF || 26) // higher = smaller file, lower quality

function ffmpeg(args) {
  execFileSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...args], { stdio: 'inherit' })
}

async function main() {
  try { execFileSync('ffmpeg', ['-version'], { stdio: 'ignore' }) } catch {
    console.error('ffmpeg not found. Install it from https://ffmpeg.org/download.html and try again.')
    process.exit(1)
  }
  const only = process.argv.slice(2)
  let files = (await fs.readdir(SRC).catch(() => [])).filter((f) => /\.(mp4|mov|webm)$/i.test(f))
  if (only.length) files = files.filter((f) => only.some((o) => f.startsWith(o)))
  if (!files.length) { console.error(`No clips found in ${SRC}`); process.exit(1) }
  await fs.mkdir(OUT, { recursive: true })

  for (const f of files) {
    const name = path.parse(f).name
    const input = path.join(SRC, f)
    const w = WIDTH[name] ?? 1280
    const mp4 = path.join(OUT, `${name}.mp4`)
    const jpg = path.join(OUT, `${name}.jpg`)
    console.log(`▶ ${f} → public/media/${name}.mp4 (${w}px)`)
    ffmpeg(['-i', input, '-an', '-vf', `scale=${w}:-2:flags=lanczos,fps=30`, '-c:v', 'libx264', '-preset', 'slow',
      '-crf', String(CRF), '-profile:v', 'high', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', mp4])
    ffmpeg(['-ss', '1', '-i', input, '-frames:v', '1', '-vf', `scale=${w}:-2:flags=lanczos`, '-q:v', '4', jpg])
    const [a, b] = await Promise.all([fs.stat(mp4), fs.stat(jpg)])
    console.log(`  ✓ ${(a.size / 1e6).toFixed(1)} MB video, ${(b.size / 1e3).toFixed(0)} KB poster`)
  }
  console.log('\nDone. Check with `npm run dev`, then commit public/media.')
}
main()
