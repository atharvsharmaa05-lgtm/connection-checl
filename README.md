# Connection Check

A single-page, client-side web app for a booth demo about youth loneliness. A visitor takes a short, research-based self-assessment, gets a warm and specific next step, and can explore a small "toolkit" — an AI practice chat, a map of nearby clubs and support, and a webcam "Sync Check" that awards a badge.

Everything runs in the browser. No backend, no database, no build step. It's designed to run on a single laptop at an in-person event with unreliable wifi, so every online feature degrades gracefully when it can't reach the network.

## Live flow

1. **Landing** — intro and a Start button.
2. **Questionnaire** — 10 items adapted from the **UCLA Loneliness Scale (Version 3)**, answered on a 4-point frequency Likert scale (Never / Rarely / Sometimes / Often). Scored 10–40.
3. **Result** — a tiered result that pairs a **cognitive reframe** (naming and gently challenging a maladaptive social thought), a **concrete action**, and a short **"why this works"** line. This structure follows the strongest evidence base for loneliness interventions (see *Research* below).
4. **Toolkit hub** — three cards:
   - **Practice Chat** *(optional)* — rehearse what to say, with a real AI model when configured (see *AI setup*), and a scripted fallback when not.
   - **Find Your People** *(optional)* — uses the visitor's location to show a map and nearby clubs/community centres (via OpenStreetMap + the free Overpass API), plus a local support line.
   - **Sync Check** *(required)* — a ~60-second webcam check-in using pose tracking; completing it awards a badge.
5. **Complete** — shows the earned badge, then resets for the next visitor.

A **Restart** button is available on every screen.

## Running it

Serve the folder over `localhost` (not `file://` — camera, mic, and location permissions only work over `localhost` or HTTPS):

```bash
cd connection-check
python3 -m http.server 8000
```

Then open **http://localhost:8000** in a modern browser (Chrome recommended for the webcam features). Any static file server works; Python is just the zero-dependency option.

## Setup before an event

Everything below lives in `index.html`.

- **Local helpline** — search for `HELPLINE_TEXT` near the top of the `<script>` block and replace `[Insert local helpline number here]` with your real, vetted local crisis/support number. This is shown to high-tier visitors and on the map screen.
- **AI practice chat (optional)** — the chat uses [Groq](https://console.groq.com)'s free API (model `llama-3.3-70b-versatile`). To enable it, open the app, go to Practice Chat, click **AI settings**, and paste a free Groq API key (no card required). It's stored only in that browser's `localStorage`. Without a key — or if the request fails — the chat falls back to a scripted rehearsal automatically, so the booth never shows a dead end.
- **Webcam** — the Sync Check asks for camera permission on first use; click **Allow**. If the camera is blocked or a second person can't be found, it falls back to a single-person "engagement energy" reading (or a sample readout) so the demo never visibly breaks.

## Graceful degradation

| Feature | If it can't reach the network / permission | Fallback |
| --- | --- | --- |
| AI practice chat | No key or request fails | Scripted rehearsal tree |
| Find Your People | Location declined or Overpass down | Message pointing to "clubs near me" / Meetup |
| Sync Check | Camera blocked or one person only | Solo engagement score / sample readout |

## Tech

- Plain HTML, CSS, and JavaScript in one file.
- [ml5.js](https://ml5js.org/) (MoveNet) for webcam pose tracking, loaded from CDN.
- OpenStreetMap embed + [Overpass API](https://overpass-api.de/) for nearby places.
- Web Speech API for optional voice input / spoken replies.
- [Groq API](https://groq.com/) for the AI chat (optional).

## Privacy

- The webcam feed stays on the device and is never recorded or uploaded.
- Location is used only to look up nearby places and is not stored.
- The Groq API key (if set) lives only in the browser's `localStorage`; chat messages go directly to Groq when the AI chat is used.

## Research basis

The questionnaire and the result screen are grounded in published work on loneliness:

- **Questionnaire** — 4-point frequency Likert format from the **UCLA Loneliness Scale, Version 3** ([Russell, 1996](https://sparqtools.org/wp-content/uploads/2018/06/UCLA-Loneliness-Scale-Version-3.pdf)).
- **Result structure** — pairs a cognitive reframe with a concrete action because meta-analytic evidence finds that **targeting maladaptive social cognitions** is the most effective lever against loneliness — more than "just socialize more" advice ([Masi, Chen, Hawkley & Cacioppo, 2011](https://journals.sagepub.com/doi/10.1177/1088868310377394); [2025 systematic review & meta-analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC12857015/)). Each result also states *why* the action helps, since spelling out the mechanism makes brief interventions land better.

This app is an educational demo. It does not diagnose and is not a substitute for professional care.
