<p align="center"><img src="logo.png" width="96" alt="Daedalus logo"></p>

# Icarus and AI apps

The built-in copilot, and Claude Desktop, ChatGPT and other AI apps working in Daedalus.

[← Back to the README](../README.md)

---

## Icarus copilot

Icarus edits the feature history through tools generated from the same feature registry the Inspector uses, so
anything you can build, it can build. Errors are fed back to it so it corrects itself, and one prompt is one undo step.

- **Engines** (the box at the top of the panel):

  | Engine | Runs on | Needs |
  |---|---|---|
  | Ollama (local, default) | your graphics card, or Ollama's cloud models | Ollama |
  | OpenAI-compatible | OpenAI (GPT), LM Studio, Jan, llama.cpp, vLLM, LocalAI, GPT4All, KoboldCpp, OpenRouter, Groq, Mistral, Google Gemini API, xAI, DeepSeek, Together, any URL | the server, or an API key |
  | Claude (API) | Anthropic's API | an API key |
  | Claude (your plan) | your Claude subscription, through Claude Code | `claude`, signed in |
  | ChatGPT (your plan) | your ChatGPT subscription, through Codex | `codex`, signed in |
  | Gemini (Google account) | your Google account, through Gemini CLI | `gemini`, signed in |

- **Ollama, any model:** models that call tools natively (`qwen3`, `qwen2.5`, `gpt-oss`, `llama3.1`,
  `mistral-small3.2`) use them directly; any other model (`gemma3`, `deepseek-r1`, `phi4`, `llava`…) gets *prompted
  tools* — Icarus lists the tools in the prompt and runs the JSON calls the model writes. *Thinking* sets reasoning
  on/off (or low / medium / high for gpt-oss). **Models…** lists what's installed (size, tools / vision / thinking,
  context), downloads recommended models with progress (including `…-cloud` models that need no graphics card) and
  deletes ones you don't use. Tool sets: *Core* (32), *Modelling* (127: everything but inventory), *Inventory* or
  *All* (168). Daedalus checks that Ollama is running and the model is downloaded before sending, streams replies,
  keeps the model loaded and tells you when it runs on the CPU.
- **OpenAI-compatible:** the gear button picks the server (presets for each of the above, or a custom URL), the API
  key (kept on this PC; `OPENAI_API_KEY` etc. also work), tools and tool-call mode. The model box lists the server's
  models. Cloud servers get the *Modelling* set (APIs allow 128 tools); models without function calling fall back to
  prompted tools automatically.
- **Your plan (Claude / ChatGPT / Gemini):** see [Prompting from Icarus](#prompting-claude-from-icarus).
- **Inputs:** attach photos or drawings (an optional render check compares the result with your reference), and
  Excel / CSV or PDF files — long sheets are read on demand, and imports of vendors, prices, parts or counts show a
  preview first.
- **Inventory:** in the 3D workspace, in DIMS (✦ Icarus) and in CAD Link, Icarus reads the inventory and, when asked,
  records stock, counts, orders, projects, production orders and revisions (each change can be undone).
- **Engineering tools:** `design_calc`, `search_reference`, `hss_sizes`, `measure`, `convert_units`.
  Icarus converts what you say ("6 ft 4 1/2 in", "50 psf") into model units.
- **Circuits:** in the Circuits module Icarus builds, wires and simulates the open circuit (Ctrl+I).


## Claude Desktop

Claude Desktop can use Daedalus directly. It gets Icarus's tools (every 3D modelling tool and every DIMS tool) and
works in your open Daedalus window. Parts build live there, and each request is one undo step. Inventory changes are
saved under your account.

1. In Daedalus, open **Help ▸ Connect to Claude Desktop…** and click **Connect**. This adds Daedalus to Claude
   Desktop's settings and keeps everything else in them; the old file is saved as `.before-daedalus`.
2. Quit and reopen Claude Desktop.
3. Ask, e.g. *"In Daedalus, model a 200×100×12 plate with four M8 holes"* or *"What's short for the RFP 1308 build?"*.
   If Daedalus is closed, Claude can open it.

It runs on your Claude plan, so it needs no Ollama and no API key. While Daedalus is open, a small tool server runs
on `127.0.0.1`, reachable only from this computer and protected by a random key. Claude Desktop starts
`python -m daedalus.mcp`, which passes Claude's tool calls to that server.

- **Where Claude Desktop keeps its settings:** Connect finds the usual place, the Microsoft Store version and newer
  installs under `%LOCALAPPDATA%\Claude-Data\<id>`. If it can't, **Choose settings file…** points it at the file, and
  the window lets you edit the file by hand (JSON check, *Insert Daedalus entry*, Save with a backup).
- **With CAD Link open:** CAD Link runs its own tool server next to Daedalus's, and Claude gets both tool sets — the
  `sw_*` / `cad_*` tools work in the CAD program. Claude can move work between them: export a SolidWorks part as STEP
  and import it into Daedalus for FEA, CAM or drawings; export a Daedalus part and insert it into the open SolidWorks
  assembly (`sw_insert_file`, mated to the selected hole, with custom properties); review a SolidWorks BOM and add it
  to DIMS. `daedalus_status` says what is open; `daedalus_open(cad="solidworks")` opens CAD Link.
- Turn the link off under Settings ▸ Claude Desktop.

## Prompting Claude from Icarus

You can also type the prompt in Icarus instead of a desktop app: pick **Claude (your plan)**, **ChatGPT (your plan)**
or **Gemini (Google account)** as Icarus's engine. Icarus hands the prompt to that company's own agent —
[Claude Code](https://claude.com/claude-code) (`claude -p`), [Codex](https://github.com/openai/codex) (`codex exec`)
or [Gemini CLI](https://github.com/google-gemini/gemini-cli) — signed in with your account, so it runs on your plan
with no API key. The agent starts the same `python -m daedalus.mcp` server, so it works through the same link and
tools as Claude Desktop, and the desktop apps keep working alongside.

- First time: install the agent and sign in once (`claude`, `codex login`, or `gemini`). The gear button finds the
  command, shows its version and checks the link; set its path there if it isn't on `PATH`.
- Tool calls show in the Icarus log as they run; the whole prompt is one undo step; Stop and Kill work as usual.
  Pictures and PDFs you attach are passed as files for the agent to read.
- The conversation continues across prompts (one agent session per chat); **New chat** starts a fresh one. The model
  box picks the agent's model (or type any name it knows).
- The agent gets only the Daedalus tools (plus reading attachments) — no shell, no file editing — and runs without
  permission prompts. Its MCP settings live in its own work folder under `~/.daedalus`, so your own settings for
  Claude Code, Codex or Gemini CLI don't change.

## Other AI apps

**Help ▸ Connect AI apps…** (also Settings ▸ AI apps) gives other desktop AI apps the Daedalus tools, the same way as
Claude Desktop: **ChatGPT desktop** together with the **Codex** CLI and IDE extension (they share
`~/.codex/config.toml`), **Gemini CLI**, **Claude Code**, **LM Studio**, **Cursor**, **Windsurf** and **VS Code**
(Copilot agent mode). Connect adds Daedalus to the app's settings, keeps everything else and saves the old file as
`.before-daedalus`; Disconnect takes it out again. ChatGPT on the web can't reach programs on your computer.
