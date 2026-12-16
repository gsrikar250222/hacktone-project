// ─────────────────────────────────────────────────────────────
//  Generate the website's realistic, camera-shot-style videos with Runway.
//
//  1. Create a project + add credits at https://dev.runwayml.com
//  2. Make an API key there and put it in a .env file (never commit it):
//        RUNWAYML_API_SECRET=key_xxx
//  3. Run:   npm run videos            (all clips)
//            npm run videos -- hero    (just one clip)
//
//  Raw clips are saved to media-src/; then `npm run videos:optimize` writes small MP4s + posters to public/media.
//  The website picks them up automatically;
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

// Shot list (also used for Higgsfield: paste the same prompt there). Setting: Madanapalle, Chittoor district,
// Andhra Pradesh, one of India's biggest tomato belts. People are shown working with dignity, never as victims.
export const SHOTS = [
  {
    file: 'hero.mp4',
    prompt:
      'Slow aerial drone push-in at sunrise over tomato fields near Madanapalle, Andhra Pradesh, India: staked rows of tomato plants ' +
      'heavy with ripe red fruit, red laterite soil, granite hills of the Eastern Ghats in soft haze. Farmers in cotton shirts, lungis ' +
      'and saris carry plastic crates of tomatoes along the field edge to a small white pickup truck. Calm, hopeful mood. ' + LOOK,
  },
  {
    file: 'harvest.mp4',
    prompt:
      'Close-up, eye-level: a Telugu woman farmer in a cotton sari and headscarf picks ripe red tomatoes from staked vines and places them ' +
      'in a stackable red plastic crate. Early-morning backlight through leaves, dew on the fruit, her confident practised hands, ' +
      'slow dolly alongside. ' + LOOK,
  },
  {
    file: 'mandi.mp4',
    prompt:
      'Madanapalle agricultural market yard (tomato mandi) at dawn: rows of tomato crates stacked high under a tin roof, traders and farmers ' +
      'talking, workers loading crates onto a small Indian mini truck and a Tata lorry, warm sodium lights mixing with sunrise, slow sideways ' +
      'tracking shot. ' + LOOK,
  },
  {
    file: 'sorting.mp4',
    prompt:
      'Small farmer-cooperative packhouse in rural Andhra Pradesh: tomatoes on a simple stainless-steel sorting table, Indian workers in ' +
      'aprons, hairnets and gloves grading them by size and colour into separate crates, daylight from open shutters, slow push-in. ' + LOOK,
  },
  {
    file: 'produce.mp4',
    prompt:
      'Slow-motion macro tabletop shot: fresh red tomatoes, small red onions, green chillies and brinjals tumbling into a woven basket on a ' +
      'rustic wooden table, water droplets catching window light, dark warm background. ' + LOOK,
  },
]

// Raw downloads go to media-src/; run `npm run videos:optimize` to compress them into public/media.
const OUT = path.resolve('media-src')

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
      console.log(`✓ Saved media-src/${shot.file}  (task ${task.id})`)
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
  console.log('\nDone. Next: `npm run videos:optimize`, check with `npm run dev`, then commit public/media and push.')
}

const exists = (p) => fs.access(p).then(() => true, () => false)
main()
