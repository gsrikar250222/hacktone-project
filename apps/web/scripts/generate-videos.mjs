// ─────────────────────────────────────────────────────────────
//  Generate the website's realistic, camera-shot-style videos with Runway.
//
//  1. Create a project + add credits at https://dev.runwayml.com
//  2. Make an API key there and put it in a .env file (never commit it):
//        RUNWAYML_API_SECRET=key_xxx
//  3. Run:   npm run videos            (all clips)
//            npm run videos -- hero    (just one clip)
//
//  Clips are saved to public/media/*.mp4. The website picks them up automatically;
//  until a clip exists, the animated illustration is shown instead.
//  ⚠️ Every clip uses Runway credits (paid). Existing files are skipped.
// ─────────────────────────────────────────────────────────────
import fs from 'node:fs/promises'
import path from 'node:path'
import RunwayML, { TaskFailedError, TaskTimedOutError } from '@runwayml/sdk'

// Veo 3.1 gives the most "real camera" look at 1920×1080.
// Override with e.g. RUNWAY_MODEL=gen4.5 RUNWAY_RATIO=1280:720 RUNWAY_DURATION=8
const MODEL = process.env.RUNWAY_MODEL || 'veo3.1'
const RATIO = process.env.RUNWAY_RATIO || '1920:1080'
const DURATION = Number(process.env.RUNWAY_DURATION || 8)

// Camera language makes the output read as real footage, not CGI.
const LOOK =
  'Photorealistic documentary footage, shot on ARRI Alexa Mini LF with a 35mm prime lens, natural light, ' +
  'shallow depth of field, subtle handheld camera movement, realistic skin and fabric textures, fine film grain, ' +
  'true-to-life colour grading. No text, no logos, no watermarks, no cartoon or CGI look.'

export const SHOTS = [
  {
    file: 'hero.mp4',
    prompt:
      'Wide aerial drone shot at golden-hour sunrise slowly pushing forward over lush green tomato fields in rural Andhra Pradesh, India. ' +
      'Rows of tomato plants heavy with ripe red tomatoes, low mist over the fields, distant hills, a small red farmhouse, ' +
      'a few farmers in colourful cotton clothing working between the rows. ' + LOOK,
  },
  {
    file: 'harvest.mp4',
    prompt:
      'Close-up of an Indian woman farmer’s hands picking ripe red tomatoes from the vine and placing them gently into a plastic crate, ' +
      'morning sunlight through leaves, dew drops on tomatoes, slow camera dolly following her hands. ' + LOOK,
  },
  {
    file: 'mandi.mp4',
    prompt:
      'Busy wholesale vegetable market (mandi) in a South Indian town at early morning: men stacking crates of tomatoes onto a small ' +
      'green Tata Ace style mini truck, sacks of onions nearby, warm light, dust in the air, the camera slowly tracks sideways. ' + LOOK,
  },
  {
    file: 'sorting.mp4',
    prompt:
      'Inside a clean food processing unit: fresh tomatoes moving on a stainless-steel sorting conveyor, workers in hairnets and gloves ' +
      'checking and sorting them by quality, water spray glistening, soft overhead light, slow push-in. ' + LOOK,
  },
  {
    file: 'produce.mp4',
    prompt:
      'Slow-motion macro tabletop shot of fresh vegetables tumbling onto a rustic wooden table: red tomatoes, purple onions, green chillies, ' +
      'orange carrots, yellow mangoes and purple brinjals, water droplets splashing, soft window light, black background. ' + LOOK,
  },
]

const OUT = path.resolve('public/media')

// Load .env without extra packages (keeps the key out of the code and out of git)
try {
  const env = await fs.readFile('.env', 'utf8')
  for (const line of env.split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/)
    if (m && !process.env[m[1]]) process.env[m[1]] = m[2].replace(/^['"]|['"]$/g, '')
  }
} catch { /* no .env file — use real environment variables */ }

async function main() {
  if (!process.env.RUNWAYML_API_SECRET) {
    console.error('Missing RUNWAYML_API_SECRET. Put it in a .env file and run: npm run videos')
    process.exit(1)
  }
  const only = process.argv.slice(2)
  const shots = only.length ? SHOTS.filter((s) => only.some((o) => s.file.startsWith(o))) : SHOTS
  await fs.mkdir(OUT, { recursive: true })
  const client = new RunwayML()

  for (const shot of shots) {
    const dest = path.join(OUT, shot.file)
    if (await exists(dest)) { console.log(`✓ ${shot.file} already exists — skipping`); continue }
    console.log(`▶ Generating ${shot.file} with ${MODEL} (${RATIO}, ${DURATION}s)…`)
    try {
      const task = await client.textToVideo
        .create({ model: MODEL, promptText: shot.prompt, ratio: RATIO, duration: DURATION })
        .waitForTaskOutput()
      const url = task.output[0]
      const res = await fetch(url)
      if (!res.ok) throw new Error(`Download failed: HTTP ${res.status}`)
      await fs.writeFile(dest, Buffer.from(await res.arrayBuffer()))
      console.log(`✓ Saved public/media/${shot.file}  (task ${task.id})`)
    } catch (err) {
      if (err instanceof TaskFailedError) {
        console.error(`✗ ${shot.file} failed:`, err.taskDetails?.failure ?? err.taskDetails)
      } else if (err instanceof TaskTimedOutError) {
        console.error(`✗ ${shot.file} is still running after 10 min. It was NOT cancelled — check it in the Runway dashboard before re-running.`)
      } else {
        console.error(`✗ ${shot.file}:`, err.message ?? err)
      }
    }
  }
  console.log('\nDone. Run `npm run dev` to see the videos, then commit public/media and push to deploy.')
}

const exists = (p) => fs.access(p).then(() => true, () => false)
main()
