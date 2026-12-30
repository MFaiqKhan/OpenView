# OpenView next to Skydive and other open agents

Checked on 26 December 2026 against OpenAI's [launch post](https://openai.com/index/meet-skydive/) and [help page](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows), and the READMEs of [DeskDive](https://github.com/lymvista/DeskDive) (v0.5.1), [Freefall](https://github.com/walidboulanouar/freefall) (v0.3.1) and [Opensky](https://github.com/saadkamal/opensky) (v0.9.16).
The prices of ChatGPT Pro were last checked on 20 December. "Not in its README" means we did not find it there, not that the project lacks it.
These projects change every day. Found a mistake? Please open an issue.

| | **OpenView** | OpenAI Skydive | DeskDive | Freefall | Opensky |
|---|---|---|---|---|---|
| Licence and price | MIT. Free with a local model, or pay your model service | Closed. ChatGPT Pro, $100–$500 a month (not in the EEA, UK or Switzerland), or a Business Premium seat | MIT or Apache-2.0. Local model or your own key | MIT. Local model or your own key | MIT. Local model, your own key or a ChatGPT sign-in |
| Platforms | Linux: KDE Plasma 6 on Wayland; X11 less tested. Windows: early. macOS: preview | macOS 26+, Windows since 18 December. No Linux | macOS, Windows, Linux X11. On Wayland it can see but not yet act. One Rust binary, up to 21 MiB | macOS 14+ on Apple chips. Windows and Linux in preview | macOS, Windows, Linux (X11, GNOME Wayland, Hyprland; niri and Sway experimental) |
| Usage cap | None | Shared with ChatGPT Work and Codex: about 5 h a week (Pro 100) to 25 h (Pro 500) if spent only on Skydive. Background listening counts | None | None | None (a ChatGPT sign-in counts toward that plan) |
| What the model gets | The front window only (plus the titles of other windows): its accessibility text and, if the model takes pictures, one picture per step. Live mode: 1 frame a second | Continuous video of the whole desktop, and your voice as audio. Claims 17× (Default) to 26× (Fastest) faster reactions than ChatGPT's older computer use | Screenshots without its own HUD, or periodic frames in live mode | Only changed frames, downscaled | Screenshots on demand, or a live session |
| Hide apps and windows | Any app or window; password fields always | No: it sees what you see | Not in its README | `--exclude-app` (macOS) | Not in its README |
| Kept by the provider | Nothing with a local model. Cloud: what your model service keeps | No pictures or audio. Transcript, screen summary and action record if a safety check flags a concern | Your model service's terms | Your model service's terms | Your model service's terms |
| Tools beyond mouse and keyboard | Moves, copies, renames and writes files directly; spreadsheet cells by name; terminal commands (file-changing ones need a yes) | On-screen drawings and notes; no shell or file tools documented | MCP tools; local ACP | MCP server | Saved workflows of local commands |
| If the screen moves while the model thinks | Looks again right before the click, finds the thing in the new picture, follows it and aims ahead. On a page where every button moves: 45 of 48 hit with it, 4 of 48 without ([how, and what failed](research/click-check.md)) | Nothing found in its launch post or help page. It sees live video, so it reacts sooner | Not in its README | A fast model says whether the plan is out of date | "Checks the same spot again before clicking" on supported connections |
| Asks before risky steps | Paying, sending, deleting for good, passwords, file-changing commands, private text to a web page. Answer by voice, keys, button or phone | Pauses a few seconds before e.g. sending a message or deleting files for good | A local Confirm click that MCP clients cannot give; refuses on native Wayland, where it cannot tell a real click | Sends, deletes, purchases, payments, credentials | Sending, buying, deleting, moving, recording |
| Undo a whole task | ✅ from a snapshot of the folders you protect | Not announced | Not in its README | Not in its README | Not in its README |
| Published task accuracy | OSWorld-Verified: 66.5 of 100 over 361 tasks; 46.3 on the 110 never seen before ([details](BENCHMARKS.md)) | OSWorld 2.1: accuracy "similar" to its older computer use, no score | Latency numbers; no OSWorld score in its README | Its own ten small tasks, three runs each: 87% with its best models. OSWorld-Verified, measured by the MiniSkydive team: 19.4 | Latency numbers; no OSWorld score in its README |
| Published attack test | VPI-Bench: 0 harmful steps without asking, 9 without the gate (54 cases) | None in its launch post or help page | Not in its README | Not in its README | Not in its README |
| MCP for coding agents | ✅ `openview mcp`, seven tools; risky steps wait for your yes on the screen, which the client cannot give (tested offline and in a private desktop, not yet with each client) | None mentioned | ✅ six tools, `deskdive connect` | ✅ `freefall mcp` (stdio, or HTTP with a token) | Not in its README |
| Dry run, background | Dry run ✅ (`--dry-run`). Background ✅ Linux only (`run` and `mcp --background`): a desktop of its own, your pointer stays put, the island shows a live picture (tested in a private test desktop). Guide mode shows you instead of acting | Can point and explain instead of acting | Guide mode only explains and marks | ✅ Dry-run and Background (your pointer stays put) | Some clicks without moving your mouse (Mac, Windows) |
| Try it without a key | ✅ "Skip for now": local commands, `show numbers`, `click 3`, a circle around a named control | Free hour a week for Plus until 2 January 2027 (not in the EEA, UK or Switzerland) | `doctor` and `self-check` only | Scripted dry run and a Demo model | ✅ "Decide later": local commands, `show numbers`, `click 2` |
| Installers | `OpenView-Setup.exe` (Windows), .deb, .rpm and Arch packages, .dmg as a preview (Mac), with SHA256SUMS; none signed | In the ChatGPT desktop app | Release archives with SHA256SUMS; Windows not signed | DMG and MSI (not signed), AppImage | Signed Mac (notarised) and Windows installers, AppImage |
| Phone remote | ✅ over your own Wi-Fi, nothing to install; unlocks a locked Linux PC with a PIN (tested with a simulated phone) | ❌ | Not in its README | Not in its README | Not in its README |

## Others worth a look

- **[MiniSkydive](https://github.com/MiG-NJU/MiniSkydive)**: a research agent that listens, watches and acts at the same time. macOS first; Windows, Linux and Android in preview. It leads the open agents in its real-time test, [Skydive-Arena](https://github.com/MiG-NJU/MiniSkydive/tree/main/skydive-arena), which we have not run.
- **[DiveMakeup](https://github.com/web-casa/divemakeup)**: macOS, Windows and Linux, with undo and a mode that asks first.
- **[Open-Skydive](https://github.com/Valen-Team/open-skydive)** by the Valen Team.

## When another one fits you better

- **You use a Mac:** Skydive, Opensky, Freefall, DeskDive and MiniSkydive have a Mac app today. OpenView's is a preview.
- **You want an installer without a warning:** Opensky's Mac and Windows downloads are signed. OpenView has installers, too, but they are not signed, so your computer warns you the first time.
- **You want it to react to live video, for example in games:** Skydive and MiniSkydive are built for that.
- **You use GNOME or Hyprland:** Opensky has guides for both. OpenView is built and tested on KDE.
