"""Tell the user when a run needs attention: a Windows notification and a file."""

import base64
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

TITLE = "Watch collector needs attention"
ALERT_PATH = Path(__file__).resolve().parents[1] / "data" / "collector" / "ALERT.txt"

# Windows PowerShell can raise notifications without extra packages
TOAST = """
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime]
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast scenario="reminder"><visual><binding template="ToastGeneric"><text>__TITLE__</text><text>__BODY__</text></binding></visual><actions><action content="OK" activationType="system" arguments="dismiss"/></actions></toast>')
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show(
    [Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def toast(title, body):
    """Show a notification that stays until dismissed. True if Windows accepted it."""
    if sys.platform != "win32":
        return False

    def safe(text):
        # XML escaping, then doubled quotes for the PowerShell single-quoted string
        return escape(text).replace("'", "''")

    script = TOAST.replace("__TITLE__", safe(title)).replace("__BODY__", safe(body))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.returncode == 0


def notify(problems, path=ALERT_PATH, show=toast):
    """Record every problem; show a short summary. No problems removes the file."""
    if not problems:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().isoformat(timespec="seconds")
    path.write_text(f"{stamp}\n" + "\n".join(problems) + "\n", encoding="utf-8")
    summary = "; ".join(problems[:3]) + (f" (+{len(problems) - 3} more)" if len(problems) > 3 else "")
    try:
        show(TITLE, summary[:300])
    except (OSError, subprocess.SubprocessError):
        pass  # the file above still records it
