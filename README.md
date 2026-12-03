# Mistry 1.0

**The agent harness for engineering.**

Mistry runs AI models on civil, structural, electrical, and mechanical engineering work—tracing every requirement, verifying hard constraints in real time with an independent reviewing engineer (Hard-Gate Judge), and delivering verified files.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/Mistryai/Mistry/main/install.sh | bash
```

Or from a local checkout:

```bash
bash install.sh
```

## Quickstart

```bash
# Verify Node.js, bundled engine, and Claude subscription auth
mistry doctor

# Launch interactive Mistry Terminal UI in current workspace
mistry

# Run headless Solver -> Hard-Gate Judge -> Fix loop
mistry run "Inspect the specs in this folder and produce the verified deliverables."
```

## Authentication (Claude Subscription or API Key)

Mistry preserves Claude Code subscription authentication out of the box:
- Set `ANTHROPIC_AUTH_TOKEN=sk-ant-oat01-...` (OAuth subscription token), **or**
- Log in once via `claude login` (`~/.claude/.credentials.json`), **or**
- Set `ANTHROPIC_API_KEY` for standard API key usage.
