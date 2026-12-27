#!/usr/bin/env python3
"""Collate the study answers into results.

Usage:
  python3 scripts/study.py export          first: writes data/study/*.csv
  python3 scripts/study-report.py          then: writes data/study/report.md and term-results.csv
  python3 scripts/study-report.py --all    include the pilot and test cohorts
  python3 scripts/study-report.py --dir <folder>

What it computes, in the order the paper needs it:
  1. Who took part: people per group, answers per term.
  2. The gap: share of answers right from the word alone, per group, for
     American study terms and for control terms, and the difference between
     the two gaps (the number the thesis rests on).
  3. Whether the sentence closes the gap.
  4. Meaning without the picture: among right answers, how often the origin was new.
  5. Wrong picture or plain guess: how often a wrong answer was the trap.
  6. One row per term, for the dataset's measured columns.

Intervals are 95% bootstrap intervals, resampling people, so a person with
many answers does not count as many people. This is the descriptive pass.
The confirmatory test in the research design is a mixed-effects logistic
model with people and terms as random effects; run it in R or Python
(statsmodels) on trials.csv once the term set and the rules are frozen.

Groups, from two profile answers only:
  US         raised in the United States
  NATIVE     raised in the UK, Ireland, Australia, New Zealand or South Africa, English spoken at home
  NONNATIVE  raised outside the United States, another language at home
  OTHER      everyone else (Canada, mixed cases). Reported, never tested.
"""
import csv
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATIVE_COUNTRIES = {'United Kingdom', 'Ireland', 'Australia', 'New Zealand', 'South Africa'}
GROUPS = ['US', 'NATIVE', 'NONNATIVE', 'OTHER']
NAMES = {'US': 'Raised in the US', 'NATIVE': 'Native English, raised elsewhere', 'NONNATIVE': 'Non-native English', 'OTHER': 'Other'}
LOWER = {'US': 'people raised in the US', 'NATIVE': 'native English speakers raised elsewhere', 'NONNATIVE': 'non-native English speakers', 'OTHER': 'others'}
MIN_PEOPLE = 5       # under this, a group's numbers are shown as too few to read
BOOT = 2000
random.seed(20261227)


def group_of(p):
    country, lang = p.get('raised_country', ''), p.get('home_language', '')
    if not country:
        return None
    if country == 'United States':
        return 'US'
    if country in NATIVE_COUNTRIES and lang in ('Only English', 'English and another language'):
        return 'NATIVE'
    if lang == 'Another language, not English':
        return 'NONNATIVE'
    return 'OTHER'


def read(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def rate(rows, key):
    return sum(int(r[key]) for r in rows) / len(rows) if rows else None


def pct(x):
    return 'n/a' if x is None else f'{100 * x:.0f}%'


def boot(people_rows, stat):
    """Bootstrap a statistic over people. people_rows maps person -> their trials."""
    ids = list(people_rows)
    if len(ids) < 2:
        return None
    out = []
    for _ in range(BOOT):
        sample = [r for i in random.choices(ids, k=len(ids)) for r in people_rows[i]]
        v = stat(sample)
        if v is not None:
            out.append(v)
    if len(out) < BOOT * 0.9:
        return None
    out.sort()
    return out[int(0.025 * len(out))], out[int(0.975 * len(out)) - 1]


def span(ci, points=False):
    if ci is None:
        return ''
    unit = ' points' if points else '%'
    return f' ({100 * ci[0]:.0f} to {100 * ci[1]:.0f}{unit})'


def main(argv):
    folder = argv[argv.index('--dir') + 1] if '--dir' in argv else os.path.join(ROOT, 'data', 'study')
    suffix = '-all' if '--all' in argv else ''
    try:
        people = read(os.path.join(folder, f'participants{suffix}.csv'))
        trials = read(os.path.join(folder, f'trials{suffix}.csv'))
    except FileNotFoundError:
        sys.exit('No export found. Run: python3 scripts/study.py export')

    group = {p['participant']: group_of(p) for p in people}
    labelled = [t for t in trials if group.get(t['participant'])]
    for t in labelled:
        t['group'] = group[t['participant']]
    by_person = {}
    for t in labelled:
        by_person.setdefault(t['participant'], []).append(t)
    roles = [r for r in ('study', 'control', 'reverse') if any(t['role'] == r for t in labelled)]
    n_people = {g: sum(1 for p in by_person if group[p] == g) for g in GROUPS}
    L = []
    say = L.append

    say('# Study results\n')
    say(f'Source: `{os.path.basename(folder)}/trials{suffix}.csv`. {"Pilot and test cohorts included." if suffix else "Pilot and test cohorts left out."}')
    say(f'Intervals are 95% bootstrap intervals over people. A group with fewer than {MIN_PEOPLE} people is marked "too few".\n')

    say('## 1. Who took part\n')
    no_label = len({t['participant'] for t in trials}) - len(by_person)
    say('| Group | People | Answers |\n|---|---|---|')
    for g in GROUPS:
        say(f'| {NAMES[g]} | {n_people[g]} | {sum(1 for t in labelled if t["group"] == g)} |')
    say(f'\n{no_label} people answered words and did not reach the seven questions. Their answers carry no group and are left out below.\n')

    def cell(g, role, key, rows=None):
        rows = [t for t in (rows if rows is not None else labelled) if t['group'] == g and t['role'] == role]
        if n_people[g] < MIN_PEOPLE or not rows:
            return 'too few'
        keep = {id(t) for t in rows}
        mine = {p: [t for t in ts if id(t) in keep] for p, ts in by_person.items() if group[p] == g}
        return pct(rate(rows, key)) + span(boot(mine, lambda s: rate(s, key)))

    for title, key, lead in (
        ('## 2. The gap: right from the word alone', 'correct_alone', 'Share of answers with the correct work meaning before any sentence.'),
        ('## 3. With a sentence around the word', 'correct_sentence', 'The same share once the sentence is shown.'),
    ):
        say(f'{title}\n\n{lead}\n')
        say('| Group | ' + ' | '.join(f'{r.capitalize()} terms' for r in roles) + ' |\n|---|' + '---|' * len(roles))
        for g in GROUPS[:3]:
            say(f'| {NAMES[g]} | ' + ' | '.join(cell(g, r, key) for r in roles) + ' |')
        say('')
        # Difference in differences: (US - other) on study terms minus the same on controls.
        for other in ('NATIVE', 'NONNATIVE'):
            if n_people['US'] < MIN_PEOPLE or n_people[other] < MIN_PEOPLE or 'control' not in roles:
                say(f'- US against {LOWER[other]}: too few people to compare.')
                continue

            def did(sample, other=other, key=key):
                def r(g, role):
                    return rate([t for t in sample if t['group'] == g and t['role'] == role], key)
                parts = [r('US', 'study'), r(other, 'study'), r('US', 'control'), r(other, 'control')]
                return None if None in parts else (parts[0] - parts[1]) - (parts[2] - parts[3])
            both = {p: ts for p, ts in by_person.items() if group[p] in ('US', other)}
            value = did([t for ts in both.values() for t in ts])
            if value is None:
                say(f'- US against {LOWER[other]}: not enough answers on both kinds of term.')
                continue
            ci = boot(both, did)
            verdict = '' if ci is None else (' The interval excludes zero.' if ci[0] > 0 or ci[1] < 0 else ' The interval includes zero: no clear gap yet.')
            say(f'- US against {LOWER[other]}: the gap on American terms is **{100 * value:+.0f} points** larger than on controls{span(ci, True)}.{verdict}')
        say('')
    say('The first bullet under section 2 is the test of "cultural, not linguistic": native English speakers raised outside the US against people raised in the US.\n')

    say('## 4. Meaning without the picture\n')
    say('Among answers right with the sentence, the share where the origin was "new to me". Answers where the person left before the two taps are left out.\n')
    tapped = [t for t in labelled if t['reveal_done'] == '1' and t['correct_sentence'] == '1']
    for t in tapped:
        t['new'] = int(t['knew'] == 'new')
    say('| Group | ' + ' | '.join(f'{r.capitalize()} terms' for r in roles) + ' |\n|---|' + '---|' * len(roles))
    for g in GROUPS[:3]:
        say(f'| {NAMES[g]} | ' + ' | '.join(cell(g, r, 'new', tapped) for r in roles) + ' |')
    say('')

    say('## 5. Wrong picture or plain guess\n')
    say('Among wrong answers from the word alone (leaving out "No idea"), the share picking the trap: the meaning the outsider\'s first reading suggests. 50% is a coin toss between the two wrong options.\n')
    wrong = [t for t in labelled if t['alone'] in ('trap', 'distractor')]
    for t in wrong:
        t['is_trap'] = int(t['alone'] == 'trap')
    say('| Group | ' + ' | '.join(f'{r.capitalize()} terms' for r in roles) + ' |\n|---|' + '---|' * len(roles))
    for g in GROUPS[:3]:
        say(f'| {NAMES[g]} | ' + ' | '.join(cell(g, r, 'is_trap', wrong) for r in roles) + ' |')
    idk = [t for t in labelled if t['alone'] == 'none']
    say(f'\n"No idea" from the word alone: ' + ', '.join(
        f'{LOWER[g]} {pct(len([t for t in idk if t["group"] == g]) / max(1, len([t for t in labelled if t["group"] == g])))}' for g in GROUPS[:3]) + '.\n')

    say('## 6. Per term\n')
    say('Full table in `term-results.csv`. The ten largest gaps (US minus everyone else, word alone), for terms with at least 5 answers on each side:\n')
    terms = {}
    for t in labelled:
        terms.setdefault(t['term_id'], []).append(t)
    out = []
    for tid, rows in terms.items():
        us = [t for t in rows if t['group'] == 'US']
        rest = [t for t in rows if t['group'] in ('NATIVE', 'NONNATIVE')]
        r = lambda rs, k: '' if not rs else round(rate(rs, k), 3)
        gap = '' if not us or not rest else round(rate(us, 'correct_alone') - rate(rest, 'correct_alone'), 3)
        new_rest = [t for t in rest if t['reveal_done'] == '1']
        out.append({'term_id': tid, 'term': rows[0]['term'], 'role': rows[0]['role'], 'n_us': len(us), 'n_non_us': len(rest),
                    'guess_rate_us': r(us, 'correct_alone'), 'guess_rate_non_us': r(rest, 'correct_alone'), 'intuition_gap': gap,
                    'sentence_rate_us': r(us, 'correct_sentence'), 'sentence_rate_non_us': r(rest, 'correct_sentence'),
                    'trap_rate_non_us': '' if not rest else round(sum(t['alone'] == 'trap' for t in rest) / len(rest), 3),
                    'origin_new_non_us': '' if not new_rest else round(sum(t['knew'] == 'new' for t in new_rest) / len(new_rest), 3)})
    out.sort(key=lambda o: (o['role'], -(o['intuition_gap'] if o['intuition_gap'] != '' else -9)))
    with open(os.path.join(folder, 'term-results.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else ['term_id'], lineterminator='\n')
        w.writeheader()
        w.writerows(out)
    top = sorted((o for o in out if o['n_us'] >= 5 and o['n_non_us'] >= 5), key=lambda o: -o['intuition_gap'])[:10]
    if top:
        say('| Term | Kind | US | Everyone else | Gap | Answers (US / else) |\n|---|---|---|---|---|---|')
        for o in top:
            say(f"| {o['term']} | {o['role']} | {pct(o['guess_rate_us'])} | {pct(o['guess_rate_non_us'])} | {100 * o['intuition_gap']:+.0f} | {o['n_us']} / {o['n_non_us']} |")
    else:
        say('No term has 5 answers on each side yet.')
    thin = sum(1 for o in out if o['n_us'] < 5 or o['n_non_us'] < 5)
    say(f'\n{thin} of {len(out)} terms have fewer than 5 answers on one side. Their rates are not reliable yet.\n')

    say('## What these numbers support\n')
    say('- They describe the people who took part. They are no estimate for developers in general: the links went to people the author chose.')
    say('- `guess_rate_us`, `guess_rate_non_us` and `intuition_gap` in `term-results.csv` match the measured columns of the dataset. Copy them into `data/annotations.csv` only after the term set is frozen and the pilot cohort is left out.')
    say('- The confirmatory test is the mixed-effects model named in the research design. This report is the descriptive pass.')

    with open(os.path.join(folder, 'report.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(L) + '\n')
    print(f'Wrote {os.path.join(folder, "report.md")} and term-results.csv: '
          f'{len(by_person)} people with a group, {len(labelled)} answers, {len(out)} terms.')


if __name__ == '__main__':
    main(sys.argv[1:])
