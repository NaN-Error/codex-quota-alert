# Codex Alerts for Windows

Get a Telegram message when your remaining Codex allowance runs low or refills. If a limit reaches 0%, you can also ask Windows to sleep, hibernate or shut down. Power actions are off by default.

<img src="preview.png" width="460" alt="Example dashboard with a weekly allowance, a 15% threshold and three Telegram notification options">

*Example data. The screenshot shows Sleep selected.*

## Install or update

Use 64-bit Windows 10 or 11 with Codex signed in to a ChatGPT account that reports usage limits. The app can find the Windows Codex app or a `codex.exe` on your PATH.

### Windows installer

1. [Download CodexAlertsSetup.exe](https://github.com/NaN-Error/codex-quota-alert/releases/latest/download/CodexAlertsSetup.exe) from [GitHub Releases](https://github.com/NaN-Error/codex-quota-alert/releases/latest). Python and the required libraries are included.
2. Close any open Codex Alerts settings window, then run Setup. The installer is unsigned. You can compare its SHA-256 digest with the release checksum using `Get-FileHash .\CodexAlertsSetup.exe`.
3. Open **Start → Codex Telegram Usage Alert**. Setup registers the background task for the current Windows user. Upgrades keep your local settings and pairing.

### Install from source

For this option, use Python 3.11 or 3.13 (64-bit) available as `python.exe`. The [Windows build instructions](windows/README.md) cover creating your own installer.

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

Open **Telegram → Notifications** and select the messages you want. All three options start enabled. Choose **Save settings** to apply changes. Turning alerts off leaves power actions unchanged.

| Notification | When it fires |
| --- | --- |
| **Low usage** | A check finds less than your chosen percentage remaining. |
| **Scheduled reset** | The previous refresh time has passed and your remaining allowance has increased in a new period. This can also be detected when your PC wakes. |
| **Possible global reset** | A check finds an early refill with a matching banked-reset balance and credit identities. The cause is an estimate. |

The first reading establishes a baseline silently. The watcher compares readings for the same account, plan and limit. It groups simultaneous refills into one message and retries failed deliveries. A change to the refresh time alone never sends a reset notification.

**Why “possible”?** [OpenAI explains that a changed allowance or date cannot confirm a global reset](https://help.openai.com/en/articles/20001498-how-resets-work-in-codex). The app skips early guesses if the banked-reset details are incomplete or changed, the last reading was over 15 minutes ago, or the scheduled refresh is within one minute. It looks for a return to 100%, or a gain of at least five percentage points to 95% or more with a later refresh time. A reset can be missed or misclassified between checks. The app never redeems resets.

### Low usage threshold

Set **Alert threshold** with the slider, the plus and minus buttons or by typing a percentage. Select **Save settings**. At 15%, for example, an alert is sent when a check finds **less than 15%** remaining.

Each Codex limit has its own status below the slider. Hover over a dot for details.

| Status | What it means |
| --- | --- |
| 🟢 Alert ready | The next check below the saved threshold will send one alert. |
| 🟡 Alert sent | Telegram accepted the alert for this period. It will be ready again when that limit resets. |

**Save a different percentage to get another alert before the reset.** For example, after a 15% warning you can lower the threshold to 5% and save. If you're already below the new threshold, the next scheduled check can send the alert. Changing only a power setting, sending a test or moving the slider back before saving keeps the current status.

The scheduled task runs while you're signed in and the PC is awake. It starts a windowless check every minute. With power actions off, the app normally queries Codex every ten minutes. Saving a new threshold prompts a check on the next scheduled run. With a power action selected, it queries every minute. Closing the settings window leaves monitoring active. **Refresh** only updates the display.

## Optional power actions

Expand **PC power at 0% → Options**, choose an action and select **Save settings**. Power controls work independently of Telegram delivery.

| Option | What happens |
| --- | --- |
| Do nothing | The PC stays on. This is the default. |
| Sleep | Windows suspends the session if sleep is supported. |
| Hibernate | Windows saves the session to disk. This option requires full hibernation to be enabled. |
| Shut down | Windows requests a normal shutdown. Open programs can block it. Save your work first. |

If **any current Codex limit** is already at 0% when you enable an action, the next eligible check can show the warning. Codex Alerts opens on top of your apps and checks that the cancel button is visible before starting the **60-second countdown**.

<img src="warning.png" width="380" alt="Example shutdown warning with 45 seconds left and a Cancel shutdown button">

Select **Cancel**, press **Esc** with the warning focused or close the warning to keep working. This skips the action for that exhausted period, even after restarting or changing your alert threshold.

If Windows prevents the cancel button from being visible at the start or end of the countdown, for example on a locked screen, the app defers the action and retries on a later check. It also rechecks usage, your saved selection and Windows support before acting.

## Privacy and troubleshooting

- The app uses the local Codex app server to read account limits. It needs no separate API key or hosted relay. It sends tests, low-quota alerts and refill summaries directly to Telegram. It doesn't forward conversations or accept remote PC commands.
- The watcher saves the last percentages, deadlines, banked-reset count and hashed identifiers locally for comparison. It sends no account or reset identifiers to Telegram.
- The token is encrypted with Windows DPAPI for the current user. The chat ID and bot username are stored locally in settings. Keep the entire `%LOCALAPPDATA%\CodexQuotaAlert` folder private, including settings, state and logs.
- If a message is missing, try **Send test**, then **Refresh**. Check the scheduled task named **Codex Telegram Usage Alert** and the local `activity.log`. If a token is exposed, revoke it in BotFather and pair a replacement.
- To pause monitoring, disable **Codex Telegram Usage Alert** in Task Scheduler. To uninstall the EXE version, close the app and remove it from **Settings → Apps → Installed apps**. The uninstaller leaves your local pairing and history in place.
- If you installed from source, close the app and remove its scheduled task and Start menu shortcut manually. Delete `%LOCALAPPDATA%\CodexQuotaAlert` only if you also want to remove your saved pairing, history and any source installation.

## Verify a source installation

From the source folder, run these commands in PowerShell. The first runs isolated tests with simulated Telegram and power calls. The second checks for live Codex limits without sending a message or requesting a power action.

```powershell
$python = Join-Path $env:LOCALAPPDATA 'CodexQuotaAlert\.venv\Scripts\python.exe'
& $python -m unittest discover -s tests -v
& $python .\codex_quota_alert.py --check
```
