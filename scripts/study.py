#!/usr/bin/env python3
"""Run the invite-only study: create links, see progress, export answers.

Usage:
  python3 scripts/study.py invite "Ravi, Chennai"       one private link for one person
  python3 scripts/study.py invite --file names.txt      one link per line of the file
  python3 scripts/study.py invite --cohort pilot "Ravi" mark the link: pilot, test, colleague, panel ...
  python3 scripts/study.py list                         who opened, who answered
  python3 scripts/study.py disable <token>              switch one link off
  python3 scripts/study.py export                       write data/study/*.csv (no names, no tokens)

Needs two values in a file named .env in the repository root (never committed):
  SUPABASE_URL=https://<project>.supabase.co
  SUPABASE_SERVICE_KEY=<the service role / secret key>

The service key reads and writes everything. Keep it on this machine only.
The label you give an invite stays in the private study_invites table.
Exports hold an anonymous participant id, never the label or the token.
"""
import csv
import hashlib
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUDY_URL = os.environ.get('STUDY_URL', 'https://openplimsoll.github.io/unwritten-curriculum/study/')
OUT = os.path.join(ROOT, 'data', 'study')
PROFILE = ['raised_country', 'home_language', 'us_years', 'us_media_childhood', 'software_years', 'us_contact', 'english_ease']
ITEMS = os.path.join(ROOT, 'site', 'public', 'study', 'items.json')
# Cohorts left out of the confirmatory files: the author's own tests and the pilot.
NOT_CONFIRMATORY = {'test', 'pilot'}


def settings():
    env = dict(os.environ)
    path = os.path.join(ROOT, '.env')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    url, key = env.get('SUPABASE_URL', '').rstrip('/'), env.get('SUPABASE_SERVICE_KEY', '')
    if not url or not key:
        sys.exit('Set SUPABASE_URL and SUPABASE_SERVICE_KEY in .env first. See study/README.md.')
    return url, key


def call(method, path, body=None, prefer=None):
    url, key = settings()
    req = urllib.request.Request(f'{url}/rest/v1/{path}', method=method,
                                 data=None if body is None else json.dumps(body).encode('utf-8'))
    req.add_header('apikey', key)
    req.add_header('Authorization', f'Bearer {key}')
    req.add_header('Content-Type', 'application/json')
    if prefer:
        req.add_header('Prefer', prefer)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            text = res.read().decode('utf-8')
            return json.loads(text) if text else None
    except urllib.error.HTTPError as err:
        sys.exit(f'Supabase answered {err.code}: {err.read().decode("utf-8")[:300]}')
    except urllib.error.URLError as err:
        sys.exit(f'No connection to Supabase: {err.reason}')


def fetch_all(table, query):
    rows = []
    while True:
        page = call('GET', f'{table}?{query}&limit=1000&offset={len(rows)}')
        if not page:
            return rows
        rows.extend(page)


def invite(args):
    cohort = ''
    if args[:1] == ['--cohort']:
        cohort, args = args[1].strip().lower()[:30], args[2:]
    if args[:1] == ['--file']:
        with open(args[1], encoding='utf-8') as f:
            labels = [line.strip() for line in f if line.strip()]
    else:
        labels = [' '.join(args).strip()]
    if not labels or not labels[0]:
        sys.exit('Give a label, for example: python3 scripts/study.py invite "Ravi, Chennai"')
    rows = [{'token': secrets.token_urlsafe(18), 'label': label[:120], 'cohort': cohort} for label in labels]
    call('POST', 'study_invites', rows, prefer='return=minimal')
    for r in rows:
        print(f"{r['label']}\n  {STUDY_URL}#k={r['token']}\n")
    print(f'{len(rows)} link(s) created' + (f', cohort "{cohort}"' if cohort else '') + '. Each link belongs to one person. Send it yourself.')
    print('\nA message to send with it:\n')
    print('  Need 4 minutes of your help with my research on the words we use at work.')
    print('  You pick a topic and answer for 6 words. No account, works on your phone.')
    print('  This link is yours alone, please do not forward it: <link>')


def listing(_):
    invites = fetch_all('study_invites', 'select=token,label,cohort,disabled,participant_id,first_opened,last_seen&order=created_at,token')
    trials = fetch_all('study_trials', 'select=participant_id&order=id')
    people = {p['id']: p for p in fetch_all('study_participants', 'select=id,profile_at&order=created_at,id')}
    count = {}
    for t in trials:
        count[t['participant_id']] = count.get(t['participant_id'], 0) + 1
    opened = sum(1 for i in invites if i['first_opened'])
    answered = sum(1 for i in invites if count.get(i['participant_id']))
    print(f'{len(invites)} invites: {opened} opened, {answered} answered at least one word, {len(trials)} answers in total.\n')
    for i in invites:
        n = count.get(i['participant_id'], 0)
        profile = (people.get(i['participant_id']) or {}).get('profile_at')
        state = 'OFF' if i['disabled'] else f'{n} words' if n else 'opened' if i['first_opened'] else 'not opened'
        if n and not profile:
            state += ', no profile'
        print(f"{state:<22} {(i['last_seen'] or '')[:10]:<11} {i['cohort'][:10]:<11} {i['label'][:36]:<37} {i['token']}")


def disable(args):
    if not args:
        sys.exit('Give the token to switch off.')
    out = call('PATCH', f"study_invites?token=eq.{urllib.parse.quote(args[0])}", {'disabled': True}, prefer='return=representation')
    print('Link switched off.' if out else 'No invite with this token.')


def cell(value):
    """A CSV-safe cell: text only, and no leading character a spreadsheet would run as a formula."""
    text = '' if value is None else str(value)
    text = ' '.join(text.split())[:300]
    return "'" + text if text[:1] in ('=', '+', '-', '@') else text


def as_dict(value):
    return value if isinstance(value, dict) else {}


def export(_):
    with open(ITEMS, encoding='utf-8') as f:
        items = {i['id']: i for i in json.load(f)['items']}
    people = fetch_all('study_participants', 'select=id,cohort,items_version,meta,profile&order=created_at,id')
    trials = fetch_all('study_trials', 'select=participant_id,term_id,block,position,payload&order=id')
    known = [t for t in trials if t['term_id'] in items]
    answered = {t['participant_id'] for t in known}
    # The public id comes from the random database key, not from the order people joined.
    pid = {p['id']: 'P' + hashlib.sha256(p['id'].encode('utf-8')).hexdigest()[:8] for p in people}
    people = sorted((p for p in people if p['id'] in answered), key=lambda p: pid[p['id']])
    cohort = {p['id']: p.get('cohort') or '' for p in people}
    os.makedirs(OUT, exist_ok=True)

    def device(meta):
        w = meta.get('w')
        return '' if not isinstance(w, (int, float)) else 'phone' if w < 600 else 'tablet' if w < 1000 else 'desktop'

    def write(name, keep):
        chosen = [p for p in people if keep(cohort[p['id']])]
        ids = {p['id'] for p in chosen}
        with open(os.path.join(OUT, f'participants{name}.csv'), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(['participant', 'cohort', 'items_version', 'device', 'topics_order', 'has_profile'] + PROFILE)
            for p in chosen:
                prof, meta = as_dict(p.get('profile')), as_dict(p.get('meta'))
                order = meta.get('topics_order')
                w.writerow([pid[p['id']], cell(cohort[p['id']]), cell(p.get('items_version')), device(meta),
                            cell(' '.join(str(x) for x in order) if isinstance(order, list) else ''), int(bool(prof))]
                           + [cell(prof.get(k, '')) for k in PROFILE])
        rows = [t for t in known if t['participant_id'] in ids]
        with open(os.path.join(OUT, f'trials{name}.csv'), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(['participant', 'term_id', 'term', 'role', 'topic', 'specificity', 'position', 'round', 'pos_in_round',
                        'alone', 'sentence', 'correct_alone', 'correct_sentence', 'pos_correct', 'pos_trap',
                        'heard', 'knew', 'reveal_done', 'rt_alone_ms', 'rt_sentence_ms', 'rt_reveal_ms', 'away_alone', 'away_sentence', 'device', 'items_version'])
            for t in rows:
                pay, item = as_dict(t.get('payload')), items[t['term_id']]
                order = pay.get('order') if isinstance(pay.get('order'), list) else []
                pos = lambda k: order.index(k) + 1 if k in order else ''
                kind = lambda v: v if v in ('correct', 'trap', 'distractor', 'none') else ''
                w.writerow([pid[t['participant_id']], t['term_id'], cell(item['term']), item['role'], item['theme'], item.get('specificity', ''),
                            t['position'], cell(pay.get('block_seq', '')), cell(pay.get('pos_in_block', '')),
                            kind(pay.get('bare')), kind(pay.get('ctx')), int(pay.get('bare') == 'correct'), int(pay.get('ctx') == 'correct'),
                            pos('correct'), pos('trap'), cell(pay.get('heard') or ''), cell(pay.get('knew') or ''), int(bool(pay.get('knew'))),
                            cell(pay.get('rt1', '')), cell(pay.get('rt2', '')), cell(pay.get('rt3', '')), cell(pay.get('away1', '')), cell(pay.get('away2', '')),
                            'phone' if pay.get('touch') else 'desktop', cell(pay.get('v', ''))])
        return len(chosen), len(rows)

    n_all, t_all = write('-all', lambda c: True)
    n_conf, t_conf = write('', lambda c: c not in NOT_CONFIRMATORY)
    print(f'Wrote data/study/participants-all.csv and trials-all.csv: {n_all} people, {t_all} answers (pilot and test included)')
    print(f'Wrote data/study/participants.csv and trials.csv: {n_conf} people, {t_conf} answers (pilot and test left out)')
    if len(trials) != len(known):
        print(f'Left out {len(trials) - len(known)} answers whose word is not in items.json.')
    print('Check small groups before publishing: a country with one or two people identifies them.')


COMMANDS = {'invite': invite, 'list': listing, 'disable': disable, 'export': export}

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(2)
    COMMANDS[sys.argv[1]](sys.argv[2:])
