# Bellhaven ownership review

Clipboard Health analyst assessment by Abdullah Zubair

I built this to check whether the facilities on Bellhaven’s website are listed under the right company in the CRM. The app shows what’s different, why it picked that account and exactly what would change if you approve it.

## Running it locally

I used Python 3.14 on macOS. Linux and WSL should work too. The app uses Unix file locks.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py practice
```

Open [localhost:8766](http://127.0.0.1:8766). Practice mode uses [made-up CRM accounts](fixtures/README.md), so you can try everything without a token. I’d start with Maplewood and New Carlisle. Both need a parent change. The difference is whether there’s still money owing on the old account.

To use the assessment CRM, stop the practice server with Ctrl+C and run `python bootstrap.py` in the same terminal. Enter your token at the hidden prompt and open [localhost:8765](http://127.0.0.1:8765). Look for the Live CRM badge.

The first run pulls the website listings, accounts and contacts. After that, the app opens where you left off. Click Run sync to compare the latest records. Only a confirmed approval can write to the CRM. You can check your decisions in Activity.

## How I matched facilities

The [scraper](scraper.py) checks the homepage as well as the directory because some communities only show up on the homepage. I also searched across all operators. If I filtered by Bellhaven first, I’d miss the accounts that still have the old owner listed.

[matching.py](matching.py) starts with the same state and either a matching city or ZIP code. It then looks for a matching street address, name, phone number or active administrator. A street match gets the most weight since a facility can change its name and keep the same building. “West” and “W” count as the same thing. The street number still matters.

If two accounts are less than two points apart, the app suggests putting the case on hold. If there’s no candidate, it suggests creating an account. An existing Bellhaven account missing from the website gets a proposed Needs Review flag. A missing listing alone doesn’t tell me the facility was sold.

For a duplicate example, search for Saline in practice mode. The phone number helps pick which account to keep. Approval marks the other one Inactive and sets `duplicate_of_account` to the ID of the account you’re keeping.

## Changing the parent

Before moving an account, [engine.py](engine.py) checks the latest CRM records against the proposal. If lifetime revenue and outstanding receivables are both positive, approval creates a new account under Bellhaven. The only field updated on the old account is `chow_current_account`, which points to the new one. That keeps the unpaid invoices with the original owner.

If there’s no revenue history or no outstanding balance, the existing account can move directly. The app reads the result back from the CRM. If a request times out while creating an account, check the CRM before trying again. The first request may have gone through.

## Daily schedule

I included a [cron example](schedule/crontab.example) for 6:15 a.m. every day, local time. It isn’t enabled by default.

```cron
15 6 * * * cd "/absolute/path/to/Bellhaven" && ./schedule/daily.sh >> "$HOME/bellhaven-sync.log" 2>&1
```

[daily.sh](schedule/daily.sh) runs `.venv/bin/python3 app.py sync`, saves the updated queue and exits. The web app can be closed. The job reads the website and CRM without approving or writing anything to the CRM.

I used local cron because the decision history lives in `data/`. Keep the same project folder and token between runs. If you reject a change today, the same proposal stays out of tomorrow’s queue. New evidence can bring it back.

1. Run `pwd` in the project folder and use that path in the cron entry. Run `chmod +x schedule/daily.sh` if needed.
2. Supply `BH_TOKEN` through a secret manager in the job’s environment. Cron won’t inherit the token you entered when opening the app. On macOS, the second example uses a Keychain password named `Bellhaven-Sandbox` under your username. Keep the token out of the crontab and Git.
3. Test `./schedule/daily.sh` with `BH_TOKEN` set in its environment. It should print counts for communities, accounts and pending proposals.
4. Run `crontab -e` and add one entry. Remove the leading `#` if you use the Keychain example. Check it with `crontab -l`.

Leave the machine awake and online at 6:15. After the first run, check `tail -n 20 "$HOME/bellhaven-sync.log"` and refresh the app. If a source fails validation, the previous queue stays in place.

## Tests

```sh
python -m unittest discover -s tests -v
node --test tests/ui.test.js
```

You only need Node for the second command. The tests cover scraping, matching, billing, stale approvals, repeat runs and the review controls. To check repeat runs yourself, reject a proposal in practice mode and click Run sync twice. The decision should still be in Activity and stay out of the queue.

I used Codex to help build the app, write tests and check the review workflow. The matching rules run locally in Python.
