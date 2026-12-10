# Bellhaven ownership review

Clipboard Health analyst assessment by Abdullah Zubair

I built this to check whether the facilities on Bellhaven’s website are listed under the right company in the CRM. The app shows what’s different, why it picked that account and exactly what would change if you approve it. The [daily schedule](#daily-schedule) keeps the queue up to date once you enable it.

## Running it locally

I used Python 3.14 on macOS. Flask serves the app locally. The frontend is plain HTML, CSS and JavaScript, so there’s no build step. Linux and WSL should work too. The app uses Unix file locks.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py practice
```

Open [localhost:8766](http://127.0.0.1:8766). Practice mode uses [made-up CRM accounts](fixtures/README.md), so you can try everything without a token. The examples use 35 public listings, so the counts will differ from the assessment CRM.

I’d start with Maplewood and New Carlisle. Maplewood can move directly. New Carlisle still has an unpaid balance, so it needs a separate account. The menu in the top right lets you reset the practice data.

To use the assessment CRM, stop the practice server with Ctrl+C and run `python bootstrap.py` in the same terminal. Enter your token at the hidden prompt and open [localhost:8765](http://127.0.0.1:8765). Look for the Live CRM badge. The token stays on the server. Pressing Return at the prompt opens practice mode if `BH_TOKEN` is unset.

The first run pulls the website listings, accounts and contacts. After that, the app opens where you left off. Click Run sync to compare the latest records. Only a confirmed approval can write to the CRM.

Review queue shows the current and proposed values side by side. Matches lists the facilities that need no changes. Activity keeps the decision notes and links to the saved accounts. CRM accounts shows the last local snapshot, including verified updates.

## How I matched facilities

I checked both the homepage and the directory because a community can appear on just one of them. [scraper.py](scraper.py) follows the directory pages, combines the links with the homepage listings and uses Beautiful Soup to read each facility page. It keeps the name, street, city, state, ZIP and care offerings, plus the phone and administrator when listed. It checks the advertised totals, page numbers, required fields and duplicate facilities before accepting the results.

[crm.py](crm.py) reads accounts and contacts in pages of 50 and checks the page numbers, totals and unique IDs. I searched across all operators. If I filtered by Bellhaven first, I’d miss the accounts that still have the old owner listed.

[matching.py](matching.py) starts with the same state and either a matching city or ZIP code. It then looks for a matching street address, name, phone number or active administrator. A street match gets the most weight since a facility can change its name and keep the same building. “West” and “W” count as the same thing. The street number still matters.

I gave the street 5 points, the phone and active administrator 4 each, the name 3, the existing Bellhaven parent 2 and the ZIP 1. These scores rank the candidates. I kept the parent weight low because that’s the field I’m trying to check.

The top account needs either a street match or a name match backed up by the phone or administrator. If it falls short, is inactive or leads the next account by less than 2 points, the app suggests a research hold. Accepting a hold or rejecting a proposal only records the decision locally.

There’s a separate judgment call even when the match is clear. The CRM uses billing addresses. A facility’s street address might be right for a visit, while its P.O. box is right for an invoice. That’s why the reviewer sees both before accepting an address change.

If there’s no candidate, the app suggests creating an account. If an active Bellhaven account has no matching website listing, the app proposes a Needs Review status and a note. A missing listing alone doesn’t tell me the facility was sold.

For a duplicate example, search for Saline in practice mode. The two records share a name, address and Bellhaven parent. The phone number helps pick which account to keep. Approval marks the other one Inactive and sets `duplicate_of_account` to the ID of the account you’re keeping. Neither record gets deleted.

## Changing the parent

Before a write, [engine.py](engine.py) fetches the accounts again and repeats the match against the saved listings and contacts. If the proposal or tracked fields changed, it stops and asks you to review the new evidence.

For a parent change, the app checks `lifetime_revenue` and `outstanding_ar`. If both are positive, approval creates a new account under Bellhaven and verifies that its billing amounts are zero. The only field updated on the old account is `chow_current_account`, which points to the new one. That keeps the unpaid invoices with the original owner.

If there’s no revenue history or no outstanding balance, the existing account can move directly. Missing or invalid billing amounts block the move.

The app records the approved change locally before sending a `POST` or `PATCH`, then reads the result back and checks it against the approved fields. The CRM client retries temporary `GET` failures. It never automatically repeats a write. If a request times out while creating an account, check the CRM before trying again. The first request may have gone through. The app keeps an unresolved write out of the queue until someone investigates it.

## Daily schedule

I included a [cron example](schedule/crontab.example) for 6:15 a.m. every day, local time. It isn’t enabled by default.

```cron
15 6 * * * cd "/absolute/path/to/Bellhaven" && ./schedule/daily.sh >> "$HOME/bellhaven-sync.log" 2>&1
```

[daily.sh](schedule/daily.sh) runs `.venv/bin/python3 app.py sync`, saves the updated queue and exits. The web app can be closed. The job reads the website and CRM without approving or writing anything to the CRM.

I used local cron because the decision history lives in `data/`, which is excluded from Git. A fresh GitHub Actions runner wouldn’t have that history. Keep the same project folder and token between runs. If you reject a change today, the same proposal stays out of tomorrow’s queue. New evidence can bring it back.

Each proposal ID comes from the first 24 hex characters of a SHA-256 hash of the proposal type, listing, account ID, tracked CRM fields, proposed changes and candidate IDs. Each run skips IDs already decided. A file lock keeps a scheduled run and a reviewer’s approval from updating the same local file at once.

1. Run `pwd` in the project folder and use that path in the cron entry. Run `chmod +x schedule/daily.sh` if needed.
2. Supply `BH_TOKEN` through a secret manager in the job’s environment. Cron won’t inherit the token you entered when opening the app. On macOS, the second example uses a Keychain password named `Bellhaven-Sandbox` under your username. Keep the token out of the crontab and Git.
3. Test `./schedule/daily.sh` with `BH_TOKEN` set in its environment. For Keychain, run the command after `&&` in the second example without the log redirection. It should print counts for communities, accounts and pending proposals.
4. Run `crontab -e` and add one entry. Remove the leading `#` if you use the Keychain example. Check it with `crontab -l`.

Leave the machine awake and online at 6:15. After the first run, check `tail -n 20 "$HOME/bellhaven-sync.log"` and refresh the app. If a source fails validation, the previous queue stays in place. Remove the entry with `crontab -e` to stop daily runs.

## Tests and audit

```sh
python -m unittest discover -s tests -v
node --test tests/ui.test.js
```

You only need Node for the second command. The 80 Python tests and 12 JavaScript tests cover scraping, matching, billing, stale approvals, concurrent requests, failed transfers, repeat runs and the review controls. To check repeat runs yourself, reject a proposal in practice mode and click Run sync twice. The decision should still be in Activity and stay out of the queue.

After a complete review, run one more comparison and use `python audit.py` to check the saved before and after records against the decisions. [audit.py](audit.py) checks for unapproved edits, missing accounts, incorrect billing transfers and proposals that would come back on the next run. It runs offline and expects the website and contacts to stay the same during the review, with no unrelated CRM edits. The private data files aren’t included in this repo.

I used Codex to help build the app, write tests and check the review workflow. The matching rules run locally in Python.
