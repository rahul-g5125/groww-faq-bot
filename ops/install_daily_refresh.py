"""Install or update the current user's macOS daily refresh LaunchAgent."""
import os
import plistlib
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
label = "local.mutualfundfacts.refresh"
domain = f"gui/{os.getuid()}"
target = Path.home()/"Library/LaunchAgents"/(label+".plist")
runtime = root/".runtime"
runtime.mkdir(exist_ok=True)
target.parent.mkdir(exist_ok=True)
definition = {
    "Label":label, "WorkingDirectory":str(root),
    "ProgramArguments":[str(root/".venv/bin/python"),"-m","app.ingest.refresh"],
    "StartCalendarInterval":{"Hour":7,"Minute":30},
    "StandardOutPath":str(runtime/"refresh.log"), "StandardErrorPath":str(runtime/"refresh-errors.log"),
}
if not Path(definition["ProgramArguments"][0]).is_file():
    sys.exit("Install the project virtual environment first")
if subprocess.run(["launchctl","print",domain+"/"+label],capture_output=True).returncode==0:
    subprocess.run(["launchctl","bootout",domain+"/"+label],check=True)
target.write_bytes(plistlib.dumps(definition))
subprocess.run(["launchctl","bootstrap",domain,str(target)],check=True)
subprocess.run(["launchctl","print",domain+"/"+label],check=True,stdout=subprocess.DEVNULL)
print("Daily refresh registered at 07:30 local time.")
