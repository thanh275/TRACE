# TRACE for macOS

[Tiếng Việt](../README.md#tiếng-việt) · [Architecture](ARCHITECTURE.md) · [Contributing](../CONTRIBUTING.md)

TRACE is a multilingual research workspace for XAUUSD. It reads MetaTrader 5 quotes, groups closed minute bars into five timeframes, evaluates ideas and records simulated trades separately from broker Demo fills. Disabling Demo on a timeframe leaves its research and paper trading available.

![AI activity in an isolated English QA session with Demo disabled](images/activity.png)

Use the globe beside the status badge to switch languages. To configure an AI provider, open **Choose AI**. The screenshot below uses sample model names and does not connect to a provider.

![English AI model picker in an isolated session](images/ai-picker.png)

[Quote checks, latency and missed entries](EXECUTION.md)

## Switching MT5 accounts

Sign in through MT5. With TraceReader 23.20 running in the same terminal, TRACE follows the active Demo or Real login. The read-only card shows the server, a short alias, currency and counts of positions and pending orders. No XAUUSD quote is needed for recognition. Real logins do not enter the research or execution pipeline.

![Read-only login in a simulated MT5 session with sample account details](images/account-monitor.png)

Before switching, wait for the current Demo account to have no open positions or pending orders and for TRACE to finish reconciling requests. An approved session stays bound to its original source. Returning to it requires fresh data and matching TraceGuard evidence. Existing stops and locks still apply.

**Updating an existing installation** · Build the new source with `/bin/bash scripts/build-mt5.sh --stage`. Quit TRACE when the account is clear and run `/bin/bash scripts/build-mt5.sh --install-staged`. Back up the previous reader, stop its service and copy `dist/MT5/TRACE.app/Contents/Resources/terminal/TraceReader.ex5` to the terminal’s `MQL5/Services` directory. Refresh Services and start one TraceReader instance. Keep TraceGuard on the approved Demo account only. The public build carries no personal approvals.

## Quick start

Use an Apple Silicon Mac with macOS 13 or newer, Xcode Command Line Tools, Node.js and the standard [MetaTrader 5 installation](https://www.metatrader5.com/en/terminal/help/start_advanced/install_mac). Open MT5, sign in to an Exness USD Demo account and select XAUUSD in Market Watch. Close MT5 normally for first-run history startup.

```sh
git clone https://github.com/thanh27592/TRACE.git
cd TRACE
./TRACE.command
```

The launcher builds locally on first run. In MT5 Navigator, refresh Services and add/start TraceReader and TraceCalendar if missing. Let the one-off history script finish before starting a second reader. Verify that closed bars and recent ticks are arriving. Only attach TraceGuard to one XAUUSD chart if you intend to enable Demo. Direct learning requires Exness-MT5Trial14. Never run multiple controllers on one account.

Choose **Chọn AI** to select a local Ollama model, ChatGPT sign-in or a separate provider API key. Check your sharing settings and spending limits before enabling any external provider. Leave **Vào lệnh Demo** unchecked for research. Real accounts are read-only. Protective checks may reject requests even after AI approval. Simulated results do not establish future performance.

See [setup details](INSTALL.md), [security](../SECURITY.md), [Apache-2.0](../LICENSE) and [third-party notices](../NOTICE).
