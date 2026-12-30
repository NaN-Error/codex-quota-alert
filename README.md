# Codex Alerts for Windows

Get a Telegram message when your remaining Codex allowance drops below a percentage you choose. If a limit reaches 0%, you can also ask Windows to sleep, hibernate or shut down. Power actions are off by default.

<img src="preview.png" width="460" alt="Example dashboard showing a weekly allowance, a 15% alert threshold, Telegram setup and the four power options">

*Example data. The screenshot shows Sleep selected.*

## Install or update

Use Windows 10 or 11 with Python 3.11 (64-bit) available as `python.exe` and Codex signed in to a ChatGPT account that reports usage limits. The app can find the Windows Codex app or a `codex.exe` on your PATH.

1. Download the repository using **Code → Download ZIP** and extract it, or clone it.
2. Close the settings window if you're updating. Open PowerShell in the folder containing `Install.ps1`.
3. Run `.\Install.ps1`. The installer creates a private Python environment, installs the listed dependencies and registers a scheduled task for your Windows account. It keeps existing settings on upgrades.
4. Reopen the app anytime from **Start → Codex Telegram Usage Alert**.

## Connect your phone

You only need Telegram on your phone. The **Connect bot** button opens the guide. If a bot is already connected, the same button says **Setup guide**.

1. [Install Telegram](https://telegram.org/apps) and sign in on your phone.
2. Open the verified [@BotFather](https://t.me/BotFather) chat. Send `/newbot`, then choose a name and a username ending in `bot`. Use a dedicated bot. Anyone with its token can control it.
3. Enter the token in the masked field on your PC and select **Find bot**. Keep the token, QR code and pairing command private.
4. Scan the QR code with your phone and tap **Start**. Alternatively, send the exact displayed `/start` line to your new bot in a private chat.
5. Select **Pair and send test alert**. Check the bot chat on your phone. You can repeat the delivery check anytime with **Send test**.

## Choose when to be notified

Set **Alert threshold** with the slider, the plus and minus buttons or by typing a percentage. Select **Save settings**. At 15%, for example, an alert is sent when a check finds **less than 15%** remaining. Each reported limit can alert once per reset period. The dashboard shows the lowest remaining percentage first, with reset times in local time.

The scheduled task runs while you're signed in and the PC is awake. It starts a windowless check every minute. With power actions off, the app normally queries Codex every ten minutes. With a power action selected, it queries every minute. Closing the settings window leaves monitoring active. **Refresh** only updates the display.

## Optional power actions

Expand **PC power at 0% → Options**, choose an action and select **Save settings**. Power controls work independently of Telegram delivery.

| Option | What happens |
| --- | --- |
| Do nothing | The PC stays on. This is the default. |
| Sleep | Windows suspends the session if sleep is supported. |
| Hibernate | Windows saves the session to disk. This option requires full hibernation to be enabled. |
| Shut down | Windows requests a normal shutdown. Open programs can block it. Save your work first. |

If **any current Codex limit** is already at 0% when you enable an action, the next eligible check can start the **60-second countdown**. Select **Cancel power action** to skip that exhausted period. The app rechecks usage, your selection and Windows support before acting. It ignores expired readings and remembers cancellations and requests across restarts. It can act again when a new quota period is exhausted.

## Privacy and troubleshooting

- The app uses the local Codex app server to read account limits. It needs no separate API key or hosted relay. It sends test messages and low-quota summaries directly to Telegram. It doesn't forward conversations or accept remote PC commands.
- The token is encrypted with Windows DPAPI for the current user. The chat ID and bot username are stored locally in settings. Keep the entire `%LOCALAPPDATA%\CodexQuotaAlert` folder private, including settings, state and logs.
- If a message is missing, try **Send test**, then **Refresh**. Check the scheduled task named **Codex Telegram Usage Alert** and the local `activity.log`. If a token is exposed, revoke it in BotFather and pair a replacement.
- To stop monitoring, disable the task in Task Scheduler. To uninstall, close the app, remove that task and the Start menu shortcut, then delete the installed folder above. This deletes your saved pairing.

## Verify the installation

From the source folder, run these commands in PowerShell. The first runs isolated tests with simulated Telegram and power calls. The second checks for live Codex limits without sending a message or requesting a power action.

```powershell
$python = Join-Path $env:LOCALAPPDATA 'CodexQuotaAlert\.venv\Scripts\python.exe'
& $python -m unittest discover -s tests -v
& $python .\codex_quota_alert.py --check
```
