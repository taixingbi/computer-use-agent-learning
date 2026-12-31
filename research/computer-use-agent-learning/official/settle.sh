#!/bin/bash
# settle.sh : run once after boot.sh start, before boot.sh save. Ends the date drift of the official image.
# mypcbench-runtime-fixup runs every 5 minutes and shifts the dates in the paycheck mails by the boot-time offset again
# each time (12 days on 2026-12-31). The offset belongs to the first run only. This takes the extra shifts back, so that a pay
# period ends on the date of its mail again, and sets the script's own "shift of this boot" to 0. The timer stays on.
D=$(cd "$(dirname "$0")" && pwd)
"$D/boot.sh" ssh 'cat > /tmp/settle.py; echo password | sudo -S -p "" systemctl stop mypcbench-runtime-fixup.timer
while [ "$(systemctl is-active mypcbench-runtime-fixup.service)" = activating ] || [ "$(systemctl is-active mypcbench-canon-patch-post.service)" = active ]; do sleep 2; done
python3 /tmp/settle.py; rm /tmp/settle.py; echo password | sudo -S -p "" systemctl start mypcbench-runtime-fixup.timer' <<'P'
import datetime, json, os, re, sqlite3, sys
sys.path.insert(0, "/opt/mypcbench/scripts"); import regen_text_fixtures_on_boot as r
c = sqlite3.connect("/data/mail.sqlite"); off = set()
for date, subject in c.execute("select date, subject from emails where subject like ?", (r.PAYCHECK_SUBJECT_PREFIX + "%",)):
    m = re.search(r"\d{4}-\d\d-\d\d", subject)
    if m: off.add((datetime.date.fromisoformat(m[0]) - datetime.date.fromisoformat(date[:10])).days)
c.close(); print("paycheck mails: days between mail and pay period:", sorted(off))
p = "/data/_seed_meta.json"; m = json.load(open(p)); step = m["last_rebase_delta_days"]
extra = round(max(off) / step) if step else 0         # mail times are UTC, so a pay period may end one day earlier
assert all(abs(d - extra * step) <= 1 for d in off), "not a whole number of extra shifts; nothing changed"
print("extra shifts:", extra, "dates taken back:", r._update_paycheck_mail_dates("/data/mail.sqlite", -extra * step))
m["last_rebase_delta_days_this_boot"] = 0
open(p, "w").write(json.dumps(m, indent=2))
P
