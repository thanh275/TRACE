# TRACE for macOS

[Tiếng Việt](../README.md#tiếng-việt) · [Architecture](ARCHITECTURE.md) · [Contributing](../CONTRIBUTING.md)

TRACE is a multilingual research workspace for XAUUSD. It reads MetaTrader 5 quotes, groups closed minute bars into five timeframes, evaluates ideas and records simulated trades separately from broker Demo fills. Disabling Demo on a timeframe leaves its research and paper trading available.

![AI activity in an isolated English QA session with Demo disabled](images/activity.png)

Use the globe beside the status badge to switch languages. To configure an AI provider, open **Choose AI**. The screenshot below uses sample model names and does not connect to a provider.

![English AI model picker in an isolated session](images/ai-picker.png)

[Quote checks, latency and missed entries](EXECUTION.md)

## Quick start

Use an Apple Silicon Mac with macOS 13 or newer, Xcode Command Line Tools, Node.js and the standard [MetaTrader 5 installation](https://www.metatrader5.com/en/terminal/help/start_advanced/install_mac). Open MT5, sign in to a dedicated Exness USD Demo account and select XAUUSD in Market Watch. Close MT5 normally for first-run history startup.

```sh
git clone https://github.com/thanh27592/TRACE.git
cd TRACE
./TRACE.command
```

The launcher builds locally on first run. In MT5 Navigator, refresh Services and add/start TraceReader and TraceCalendar if missing. Let the one-off history script finish before starting a second reader. Verify that closed bars and recent ticks are arriving. Only attach TraceGuard to one XAUUSD chart if you intend to enable Demo. Direct learning requires Exness-MT5Trial14. Never run multiple controllers on one account.

Choose **Chọn AI** to select a local Ollama model, ChatGPT sign-in or a separate provider API key. Check your sharing settings and spending limits before enabling any external provider. Leave **Vào lệnh Demo** unchecked for research. Never use a real-money account. Protective checks may reject requests even after AI approval. Simulated results do not establish future performance.

See [setup details](INSTALL.md), [security](../SECURITY.md), [Apache-2.0](../LICENSE) and [third-party notices](../NOTICE).
