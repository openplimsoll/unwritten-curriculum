# The Study

An invite-only page. Each person gets one private link from the author. The link is the login. Nobody enters without one.

- Page: `site/public/study/` (published at https://openplimsoll.github.io/unwritten-curriculum/study/)
- Database setup: `study/supabase.sql`
- Author's command: `scripts/study.py`
- Question items: `site/public/study/items.json`
- How the items and the research design were produced: `study/swarm-output-2026-12-27.json`
- App review findings, plus 22 proposed stronger items not yet in the study: `study/app-review-and-proposed-items-2026-12-27.json`
- Demo, saves nothing: https://openplimsoll.github.io/unwritten-curriculum/study/#demo

## What a participant does

1. Opens the link and agrees to take part.
2. Picks a topic by work context. One round has up to 6 words and takes 3 to 4 minutes.
3. For each word: answers from the word alone, answers again with a sentence, then sees where the word comes from and taps twice.
4. After the first round, answers seven questions about where they grew up and how they work.
5. Picks another topic, skips a topic, or stops. The same link resumes later.

Both answers are saved before the reveal, so a closed page loses nothing.

## One-time setup (about 10 minutes)

1. Create a project at supabase.com.
2. Open the SQL editor, paste the whole of `study/supabase.sql`, and run it.
3. In the project's API settings, copy the Project URL and the anon (publishable) key into `site/public/study/config.js`. Both are public by design. Commit and push.
4. Create a file named `.env` in the repository root with two lines. Git ignores this file.

   ```
   SUPABASE_URL=https://<project>.supabase.co
   SUPABASE_SERVICE_KEY=<the service role / secret key>
   ```

   The service key reads everything. Keep it on your machine. Never paste it into the page, a chat, or a commit.

Until step 3 is done, an invite link shows "The study is not open yet" and saves nothing. The demo address works at any time.

## Invite, watch, export

```bash
python3 scripts/study.py invite "Ravi, Chennai"     # prints one private link
python3 scripts/study.py invite --file names.txt    # one link per line
python3 scripts/study.py invite --cohort pilot "Ravi"   # mark the link: pilot, test, colleague, panel
python3 scripts/study.py list                       # who opened, who answered
python3 scripts/study.py disable <token>            # switch one link off
python3 scripts/study.py export                     # writes data/study/*.csv
```

## Collate the answers

```bash
python3 scripts/study.py export        # database -> data/study/*.csv
python3 scripts/study-report.py        # -> data/study/report.md and term-results.csv
python3 scripts/study-report.py --all  # include the pilot and test cohorts
```

The report sorts people into three groups from two answers (country raised in, language at home): raised in the United States, native English speakers raised elsewhere, and non-native English speakers. It then gives:

1. People per group and answers per term.
2. The gap: share right from the word alone, per group, for American terms and for controls, and how much larger the gap is on American terms. This is the number the thesis rests on.
3. The same after the sentence.
4. Among right answers, how often the origin was new.
5. Among wrong answers, how often the person chose the trap.
6. One row per term in `term-results.csv`, with `guess_rate_us`, `guess_rate_non_us`, and `intuition_gap`: the measured columns the dataset is waiting for.

Every share carries a 95% interval. A group under 5 people prints "too few". The report is the descriptive pass. The confirmatory test named in the research design is a mixed-effects model; run it on `trials.csv` once the term set is frozen.

The label you type stays in the private `study_invites` table. The export holds an anonymous participant code, never the label or the link. You are still able to see who answered what in the database, and the consent text says so.

The export writes two pairs of files. `participants-all.csv` and `trials-all.csv` hold everyone. `participants.csv` and `trials.csv` leave out the `pilot` and `test` cohorts. `data/study/` is ignored by git until you decide what to publish: in a small invited group, a country with one or two people identifies them.

## How the page is protected

- The three tables have row level security on and no policies. The public key reads and writes nothing directly.
- The page calls four database functions. Each one checks the invite link first.
- A link is 24 random characters. Guessing one is not practical.
- The link sits after `#` in the address, so the web host never receives it.

## Before real invitations

1. Run `study/supabase.sql` on the real project and test one link yourself with `--cohort test`. The SQL was reviewed and the page was tested against a stand-in database. It has not run on Supabase yet.
2. Run a pilot with about 10 people you know, marked `--cohort pilot`, across the three groups: raised in the United States, native English speakers raised elsewhere, and everyone else.
3. Read the export. Check the real time per round and correct the "3 to 4 minutes" on the start screen.
4. Decide the term set. See the next section.
5. Freeze `items.json` and change its `version`. Changing items mid-study weakens the result.

## What the reviewers found about the term set

Four reviewers rated how American each of the 38 study terms is. Only 4 rated high: punt, pinch hitter, full-court press, drink the Kool-Aid. 13 rated medium and 21 rated low: the meaning or the picture is known in the UK, Australia, or India through film, sport, or work. Run as it stands, the study will likely show a small gap between Americans and other native English speakers.

Two sets of stronger items are drafted and reviewed, and wait for your decision in `study/app-review-and-proposed-items-2026-12-27.json`:

- 12 sharper American terms, such as Monday morning quarterback, inside baseball, call an audible, batting a thousand, in the bullpen.
- 10 reverse-direction terms from British and Indian English, such as sticky wicket, damp squib, out of station, fresher, lakh. Americans should do worse on these. A gap in both directions is the strongest evidence the study is able to produce.

## Known gaps

- A skipped topic and "I am done for now" are not recorded as events. The order of topics shown to each person is recorded.
- No attention checks and no look-up question. Response times and a count of times the person left the page are stored per screen.
- The written exclusion rules in the research design assume fixed 18-word sessions. They need rewriting for free rounds before the real study.
- Participants choose topics, so topic choice is self-selected. Each round still mixes study and control words.
