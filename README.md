# AC Energy Manager

Controls GO DAIKIN (Philippines) units, logs their power use and recommends savings.

**Unofficial.** It uses server addresses from the open-source `godaikin_ph` project (Apache-2.0), not from
Daikin documentation. Ownership of those addresses is not confirmed. Use a Daikin password you use nowhere
else, and keep the Daikin app and remotes as backup. Do not rely on this for critical cooling.

## Try the demo (no Daikin login)

    pip install -r requirements.txt
    uvicorn app:app --port 8000

Open http://localhost:8000. Units and history are simulated until Daikin login details are set.

## Go live

1. Run `daikin_read_test.py` and check the readings against the GO DAIKIN app.
2. Put the **contents** of this folder in a **private** GitHub repository, so `render.yaml` is at the top level.
3. In Render, choose New > Blueprint and pick the repository.
4. Enter the secrets in Render only. Never put them in the code.
5. Leave `CONTROL_ENABLED` as `false` and compare readings for a day.
6. Set `CONTROL_ENABLED` to `true`, then test one unit while standing beside it.

| Variable | Purpose |
|---|---|
| `DAIKIN_USERNAME`, `DAIKIN_PASSWORD` | GO DAIKIN login. Leave blank for demo mode |
| `APP_PASSWORD` | Dashboard login, 10+ characters. Required for real units |
| `CONTROL_ENABLED` | `true` allows control. Anything else is read-only |
| `GROQ_API_KEY` | Optional. Turns on the AI adviser using Groq |
| `ANTHROPIC_API_KEY` | Optional alternative, using Claude. Groq is used if both are set |
| `AI_MODEL` | Optional. Default `openai/gpt-oss-120b` for Groq, `claude-sonnet-5-6` for Claude. If you switch provider, change or clear this |
| `DB_PATH` | Database location. Use a persistent disk or history can be lost |
| `SECRET_KEY` | Keeps people signed in across restarts |
| `POLL_SECONDS` | Reading interval. Default 60, minimum 30 |

Run only one copy (one worker) so energy is not logged twice.

## How the numbers work

- **kWh** adds up each unit's reported watts over time. It is an estimate, not a billing meter. Gaps over
  5 minutes are skipped, not guessed.
- **After-hours saving** assumes none of the running outside working hours was needed.
- **Temperature saving** uses your chosen percentage per degree. The 4% default is an assumption.
- Monthly figures appear after 3 days of logged data.
- The AI adviser (Groq or Claude) receives unit names, readings, settings and totals. It gets no logins.

## AI changes and approval

- The AI can propose changes. Nothing is sent until a signed-in person taps **Approve** on that change.
- The app drops proposals outside its limits: 22-28°C, no more than 2°C per change, never turning a unit on, and
  turning off only outside your working hours.
- A proposal expires after 30 minutes, works once, and is refused if the unit's settings have changed since.
- Approval needs `CONTROL_ENABLED=true`. Every change is listed in Change history.
- In the demo without an AI key, the advice is a labelled sample, not AI.
