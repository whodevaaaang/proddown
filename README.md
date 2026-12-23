# Prod Down: idea in, post out

Real engineering stories, written from real sources and posted to **Instagram** (carousels and
Reels) and **YouTube Shorts**.

```
 YOU: open a "Post idea" issue on GitHub (works from your phone)
   │
   ▼
 Research ── fetches your links, or the best Wikipedia match
   ▼
 Write ───── the LLM writes ONLY from that source (no made-up facts)
   ▼
 Render ──── carousel slides + 9:16 reel with transitions (+ your music)
   ▼
 Publish ─── Instagram carousel / Reel  +  YouTube Short
   ▼
 Reply ───── the bot comments the live links on your issue and closes it
```

### What a reel looks like
Each reel is an **animated, voiced video**, about 50–60 seconds:
- 🎙️ **Natural human voice**: George, a British male neural voice (Kokoro), free and running
  offline. Switch voices in `config.yaml`, or use ElevenLabs for the most human sound (paid).
- 🤖 **3D story shots acted by the page's robot engineer**, rendered in a real 3D engine: a
  server aisle whose racks die in a red wave, the robot at its desk running a command, a monitor
  close-up where a progress bar blows past the "intended" mark, a control room whose dashboards go
  dark. Hard cuts between shots, film-style.
- 🎬 **Motion graphics picked to match each beat of the story**:
  hook headline slamming in · AI image scenes with cinematic motion · a number counting up inside
  a ring · a terminal typing a real command (and crashing red) · a system diagram where a box
  fails and the failure cascades · a timeline drawing itself · "expected vs actual" cards ·
  numbered steps · the lesson highlighted word by word
- 💥 **Sound design**: whooshes on transitions, impacts with camera shake and flashes, typing
  clicks, pops, a ding when the counter lands. All generated from scratch, so they're royalty-free.
- 💬 **Word-by-word captions** synced to the voice, plus a progress bar and a follow card
- 🎵 Your own music, automatically lowered under the voice (put tracks in `assets/music/`)

**Cost: ₹0 by default.** Script: Gemini free tier. Voice: Kokoro, which is open source and runs
offline. Images: Pollinations FLUX, free; add a free `POLLINATIONS_KEY` to make it faster and
remove watermarks. If image generation fails, the animated scenes still render, so a post never
fails. A reel takes about 10–15 minutes to render on GitHub's free runners (3D runs on the CPU).

In between your ideas, it posts **automatically twice a day**, rotating through 4 series:

| Series | Where the facts come from |
|---|---|
| 🔴 **Outage Autopsy** | 240+ real public postmortems (Dan Luu's curated list): AWS, Cloudflare, GitHub… |
| 🟠 **How India Runs** | Engineering blogs: Swiggy, Hotstar, Flipkart, Razorpay, Zerodha, PhonePe… |
| 🟡 **CVE in 60 Seconds** | CISA's list of vulnerabilities **actively exploited right now**, plus NVD scores |
| 🟣 **Bugs That Cost Crores** | Wikipedia: Knight Capital, Ariane 5, Mars Climate Orbiter, Therac-25… |

Every post links its source in the caption. Nothing is repeated (tracked in `data/history.json`).

---

## Daily use

### Drop an idea
GitHub repo → **Issues → New issue → "Post idea"** → fill it in → **Submit**.

- **Idea**: the topic plus *your* angle. Your angle is what makes it yours and not generic.
- **Source links**: optional, but best. Paste the article or postmortem you want it based on.
- **Series**: pick one, or "Auto" for your own style.
- **When**: *Publish now*, or *Preview first*. With preview, the bot replies with links. Comment
  `/publish` on the issue and it goes live.

About 5 minutes later the bot comments the Instagram and YouTube links and closes the issue.
**Only you can trigger posts.** Issues or comments from anyone else are ignored.

### Run a series by hand
**Actions → Prod Down → Run workflow** → choose a series, format, and whether to publish.

---

## One-time setup (about 45 minutes)

### 1. Test on your PC (no keys needed)
```bash
pip install -r requirements.txt
python -m playwright install chromium
# also install ffmpeg: `winget install ffmpeg` (Windows) / `brew install ffmpeg` (Mac)
python main.py preview --sample                 # AI reel from the sample AWS story
python main.py preview --sample --format both   # ...plus the carousel slides
```
Look in `posts/_preview/`: `reel.mp4`, `reel_cover.jpg`, `caption.txt`, `youtube.txt`, and
`_work/` (the voice file and each scene's AI image, handy for judging quality).

### 2. LLM key (free)
**aistudio.google.com** → *Get API key*. Copy `.env.example` to `.env` and fill `GEMINI_API_KEY`. Then try
a real post:
```bash
python main.py preview --pillar cve
python main.py preview --idea "Why IRCTC Tatkal crashes at 10 AM"
```

### 3. Instagram
1. Instagram app → Settings → *Account type and tools* → **Switch to professional account**
   (Creator is fine).
2. **developers.facebook.com** → *My Apps* → *Create app* → choose the **Instagram** use case.
3. *Instagram → API setup with Instagram login* → *Add account* → log in → **Generate token**
   → that's `IG_ACCESS_TOKEN`.
4. Get your user ID:
   `curl "https://graph.instagram.com/v25.0/me?fields=user_id,username&access_token=TOKEN"`
   → `user_id` is `IG_USER_ID`.

### 4. YouTube
1. **console.cloud.google.com** → new project → *APIs & Services → Library* → enable
   **YouTube Data API v3**.
2. *OAuth consent screen* → External → fill in the app name and your email → add yourself as a
   test user → then **Publish app** (set it to *In production*). In *Testing* mode, Google's
   refresh tokens expire after 7 days. You'll see an "unverified app" warning when you log in.
   That's fine for your own channel.
3. *Credentials → Create credentials → OAuth client ID → Desktop app* → download the JSON.
4. On your PC: `python main.py youtube-auth client_secret_XXXX.json` → log in with the channel's
   Google account → it prints `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
5. **Request the API audit**: fill in the *YouTube API Services – Audit and Quota Extension Form*.
   Until it's approved, API uploads are locked to private with no appeal. That's why
   `youtube.mode` starts as `"manual"`: the bot prepares each Short and gives you the download link
   plus the title and description. You upload it in YouTube Studio, which takes about 30 seconds.
   **After approval, set `youtube.mode: "auto"` in `config.yaml`.**

### 5. GitHub
1. Create a **public** repo (free GitHub Pages needs public). Upload this folder, including
   `.github/`. **Never upload `.env` or the client_secret JSON.**
2. *Settings → Pages* → *Source*: **GitHub Actions**.
3. *Issues → Labels* → create a label named **`idea`**.
4. *Settings → Secrets and variables → Actions* → add:
   `GEMINI_API_KEY`, `IG_USER_ID`, `IG_ACCESS_TOKEN`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`,
   and optionally `POLLINATIONS_KEY`
5. Test: *Actions → Prod Down → Run workflow* with **Publish unticked**. Download the result from
   the run's *Artifacts*. When it looks right, run it again with Publish ticked.

### Every ~50 days
`python main.py refresh-token` → paste the new token into the `IG_ACCESS_TOKEN` secret.

---

## Customising (`config.yaml`)

| Want to… | Change |
|---|---|
| Your handle and page name | `handle`, `page_name` |
| Series order and frequency | `rotation` (and the `cron` lines in `.github/workflows/post.yml`) |
| Reel vs carousel mix | `formats`: `["reel"]` (default), `["reel", "carousel"]`, `["both"]` |
| Voice | `voice.kokoro_voice` (`bm_george`, `am_michael`, `am_fenrir`, `bm_lewis`…), `voice.speed`; Hindi: `hm_omega` with `kokoro_lang: "hi"` |
| Most human voice (paid) | `voice.provider: "elevenlabs"` + `ELEVENLABS_API_KEY` secret |
| Image look | `visuals.style` (all series) and `pillars.<name>.mood` (per series) |
| Better images (paid, ~$0.04 each) | `visuals.providers: ["gemini", "pollinations"]` with billing on your Gemini key |
| How a series is written | `pillars.<name>.style` |
| Series colours and labels | `pillars.<name>.label / accent / accent2` |
| More Indian companies | add feeds under `sources.india_feeds` (broken feeds are skipped) |
| More famous bugs | add Wikipedia titles under `sources.bug_topics` |
| Music | put tracks you made in `assets/music/` |

## Credits

- Robot character: "RobotExpressive" by Tomás Laulhé (Quaternius), CC0, with facial morphs added by
  Don McCurdy. Consider supporting the creator's Patreon.
- 3D engine: three.js (MIT). Voice: Kokoro-82M (Apache-2.0).

## Keep it good (and monetisable)

- **Skim each post after it goes live.** It's grounded in sources, but LLMs can still slip, and
  one wrong fact hurts an education page.
- **Add your own angle.** Your ideas, your voice and your music are what separate this from the
  template "AI slop" that YouTube won't monetise.
- CVE posts never include exploit steps, only impact and fixes.
- Posts carry Instagram's AI-generated label (`mark_as_ai_generated: true`), and Shorts are
  marked as containing synthetic media on YouTube (`youtube.synthetic_media: true`).
