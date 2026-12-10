# Bellhaven ownership review

Clipboard Health analyst assessment by Abdullah Zubair

This is a small local app for checking which facilities belong to Bellhaven Senior Living. It compares Bellhaven’s website with the assessment CRM and shows the evidence for each suggested change. You can try the full review flow without a token.

For a quick look, start in practice mode and try the two examples below. Both involve an ownership change, but only one allows the existing account to move.

The [daily schedule](#daily-schedule) shows how to refresh the queue each morning with cron.

## Run it locally

I used Python 3.14 on macOS. The app uses Unix file locks, so use macOS, Linux or WSL. The frontend is plain HTML, CSS and JavaScript. There’s no frontend build step.

From this folder, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py practice
```

Open [localhost:8766](http://127.0.0.1:8766). The Practice badge means all changes stay on your machine. Try Maplewood for a direct parent change and New Carlisle for an account with an unpaid balance. Approve one, reject another, then click **Run sync** twice to repeat the comparison and check Activity. The menu in the top right lets you reset the sample data.

The [practice accounts](fixtures/README.md) are made up. They use the 35 public listings, so the practice counts will differ from those in the assessment sandbox.

## Use the assessment sandbox

Stop the practice server with Ctrl+C, then run `python bootstrap.py` in the same environment. Paste your assessment token at the hidden prompt. Pressing Return with no token opens practice mode if BH_TOKEN is unset.

Open [localhost:8765](http://127.0.0.1:8765) and check for the Live CRM badge. The first launch fetches the website, accounts and contacts. Later launches load the last saved state. Click **Run sync** for a fresh comparison.

- Sync reads the CRM. Only a confirmed approval can write to it.
- Review queue shows the original values, proposed fields and source listing. Matches shows locations that need no edits.
- Activity keeps decisions and links to saved accounts. CRM accounts shows the latest local snapshot, including verified write results.
- Keep the same project folder and token between runs. The local history lives under `data/` and is excluded from Git. A fresh clone won’t remember a previous rejection or hold.

## Daily schedule

I chose local cron because the app keeps decisions in `data/` on the reviewer’s machine. A fresh GitHub Actions runner wouldn’t have that history. The [cron example](schedule/crontab.example) is included for the assessment. It hasn’t been installed.

```cron
15 6 * * * cd "/absolute/path/to/Bellhaven" && ./schedule/daily.sh >> "$HOME/bellhaven-sync.log" 2>&1
```

At **6:15 a.m. every day** in the machine’s local time, [daily.sh](schedule/daily.sh) runs `.venv/bin/python3 app.py sync` and exits. It reads Bellhaven’s listings and the CRM accounts and contacts, compares them, and saves the review queue locally. The web server can be off. **The job never approves a proposal or writes to the CRM.**

The app checks each proposal against saved decisions. If you reject a change today, the same proposal stays out of tomorrow’s queue. A change in the underlying evidence can bring it back for review.

### Enable and check the job

1. Finish the local setup above. In the same project folder, run `pwd` to get the absolute path and `chmod +x schedule/daily.sh` to ensure cron can run the script.
2. Supply the same `BH_TOKEN` to the job through a secret manager. Cron won’t inherit the token entered at the app’s launch prompt. On macOS, you can use the alternative line in [crontab.example](schedule/crontab.example) with a Keychain generic password named `Bellhaven-Sandbox` under your macOS username. Keep the token out of the repository and crontab.
3. Test the job from the project folder with `./schedule/daily.sh` and the token available in its environment. For Keychain, use the command after `&&` in the alternative line without the log redirection. A successful run prints the counts of communities, accounts and pending proposals.
4. Run `crontab -e`, paste **one** entry, replace the example path with the path from step 1 and remove the leading `#` if using Keychain. Save and run `crontab -l` to confirm the entry.
5. After the first scheduled run, check `tail -n 20 "$HOME/bellhaven-sync.log"` for the counts or any errors. Open or refresh the app to see the queue.

The machine needs to be awake and online at 6:15. If a source fails validation, the job exits before replacing the saved queue. To stop daily runs, remove the entry with `crontab -e`.

## How the matching works

[The scraper](scraper.py) follows the directory pages and homepage links, then reads the individual community pages with Beautiful Soup. It stops if the counts don’t add up or a required field is missing. [The CRM client](crm.py) fetches 50 records at a time and checks the total and unique IDs.

[The matcher](matching.py) looks across all operators. A candidate must share the state and either the city or ZIP. It also needs a matching street, name, phone or active administrator. Abbreviations like “West” and “W” compare equally. Street numbers still matter.

| Evidence | Points |
| --- | ---: |
| Street after normalization | 5 |
| Phone | 4 |
| Administrator listed as an active contact | 4 |
| Name | 3 |
| Already under Bellhaven | 2 |
| ZIP | 1 |

The points rank candidates. They aren’t probabilities. A lead of less than two points goes to review. So does an inactive winner or a candidate without either a matching street or a name backed up by a phone or administrator. A shared street alone doesn’t establish a duplicate.

To try a duplicate, search for Saline in Practice. The copy with the matching phone stays active. Approving the duplicate proposal marks the other copy Inactive and sets its `duplicate_of_account` to the survivor's ID. Nothing gets deleted.

A missing website listing is a weaker signal. The app proposes a Needs Review status and a note so someone can confirm ownership before changing the parent. For a close tie, it offers a local research hold that leaves the CRM alone.

## Billing and writeback

For a parent change, [the review engine](engine.py) checks lifetime revenue and outstanding accounts receivable. If both are positive, it creates a new account under Bellhaven, verifies it, then sets only `chow_current_account` on the old record. With zero revenue or no open balance, the existing account can move directly.

Before a write, the engine fetches current accounts and checks that the reviewed proposal still applies. It records the attempt locally, sends the approved fields and reads the result back. If a create times out, check the CRM before trying anything else. The account may already exist. The app flags uncertain writes for investigation instead of retrying them automatically.

## Tests and audit

```sh
python -m unittest discover -s tests -v
node --test tests/ui.test.js
```

Node is only needed for the second command. The public checkout runs 80 Python tests and 12 JavaScript tests. The tests cover scraped page counts, matching, stale approvals, concurrent requests, failed transfers and the review controls.

For a completed single review run, `python audit.py` compares the local baseline and final ledger against the decisions. Run a fresh sync first. This strict comparison expects the same website snapshot and no unrelated CRM edits during that window. The private ledgers aren’t in this repo.

## Development notes

I used ChatGPT and Codex to build the app, write tests and check the review workflow. The matching code is in Python and runs locally without an AI service.
