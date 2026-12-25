# Contributing to NetWatch

Thanks for your interest! A few notes:

## Adding router support

The most valuable contribution is support for non-FritzBox routers. The
interface is small — implement a `RouterProvider` in `src/router.py` that
returns a `RouterLineStatus`. The FritzBox provider is the reference.

Nothing calls `src/router.py` yet: `src/main.py` reads the FritzBox directly
(`src/fritzbox.py`). A new provider also has to be wired in there.

What's useful to expose, in priority order:
1. Downstream/upstream sync rate
2. Physical max attainable rate
3. SNR margin / attenuation
4. Connection drops / line errors

## Running from source

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m pytest tests/ -v
python -m src.main          # monitoring and dashboard on port 8080
```

## Style

- Keep the monitoring loop non-blocking; slow work (speed tests, router
  logins) belongs on its own timer/thread.
- Every schema change needs a forward-only migration in `database.py`.
- Don't break the "rule out the measuring device" guarantee — keep resource
  sampling intact.

## Privacy

Never commit real credentials, IPs, or captured data. `config/config.yaml`,
the database, logs and reports are git-ignored for this reason.
