#!/usr/bin/env python3
"""Reads school term dates from each council's page and bank holidays from gov.uk into terms.json.

    python3 tools/update_terms.py           update the file
    python3 tools/update_terms.py --check   change nothing, only report

Each school year is replaced only if everything read for it passes the checks in `validate`. Otherwise the old
dates for that year stay and the problem is reported. Problems more than a year ahead are only noted.
Exit code: 0 no change, 10 dates changed, 1 something needs a person.
"""
import concurrent.futures, datetime, html, json, pathlib, re, sys, urllib.parse, urllib.request

FILE = pathlib.Path(__file__).resolve().parent / "terms.json"
BANK_HOLIDAYS = "https://www.gov.uk/bank-holidays.json"
COUNCILS = {
    "bromley": "https://www.bromley.gov.uk/schools-colleges/school-term-dates/3",
    "lewisham": "https://lewisham.gov.uk/myservices/education/schools/term-dates",
    "croydon": "https://www.croydon.gov.uk/schools-and-education/schools/school-term-and-holiday-dates",
    "southwark": "https://www.southwark.gov.uk/schools-and-education/school-term-and-holiday-dates",
    "greenwich": "https://www.royalgreenwich.gov.uk/schools-and-education/school-term-dates",
}
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
MONTHS = "January February March April May June July August September October November December".split()

DATE = rf"({'|'.join(DAYS)})\s*(\d{{1,2}})(?:st|nd|rd|th)?\s+({'|'.join(MONTHS)})(?:\s+(20\d\d))?"
# Anchored at the start of the line, so "Half term: Monday ..." and "Easter holiday is ..." don't match.
TERM = re.compile(rf"^(?:Term \d\s*:?\s*)?{DATE}\s*(?:to|-|–|—)\s*{DATE}", re.I)
YEAR = re.compile(r"^(?:(?:School )?terms? dates|Academic year)\s+(20\d\d)\s*(?:to|/|-|–)\s*(?:20)?(\d\d)\b", re.I)

class Problem(Exception): pass

def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; school-streets-prototype/0.1)"})
    with urllib.request.urlopen(request, timeout=30) as reply: return reply.read().decode("utf-8", "replace")

def lines(page):
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", page)
    page = re.sub(r"(?i)<(?:/?(?:p|li|h\d|tr|td|th|div|ul|ol|table|section)|br)\b[^>]*>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    return [l for l in (re.sub(r"\s+", " ", l).strip() for l in text.split("\n")) if l]

def read_date(weekday, day, month, year, school_year):
    month = [m.lower() for m in MONTHS].index(month.lower()) + 1
    expected = school_year if month >= 8 else school_year + 1
    label = f"{weekday} {day} {MONTHS[month - 1]} {expected}"
    if year and int(year) != expected: raise Problem(f"{label}: the page says {year}")
    try: date = datetime.date(expected, month, int(day))
    except ValueError: raise Problem(f"{label} does not exist")
    if DAYS[date.weekday()].lower() != weekday.lower():
        raise Problem(f"{label} is really a {DAYS[date.weekday()]}")
    return date

def read_terms(page):
    """{first year of school year: [(start, end), ...], or the Problem with it}"""
    years, current = {}, None
    for line in lines(page):
        if heading := YEAR.match(line):
            current = int(heading[1])
            if (current + 1) % 100 != int(heading[2]): raise Problem(f"odd heading: {line!r}")
        elif (found := TERM.match(line)) and current:
            g = found.groups()
            terms = years.setdefault(current, [])
            if isinstance(terms, Problem): continue
            try: terms.append((read_date(*g[:4], current), read_date(*g[4:], current)))
            except Problem as problem: years[current] = problem
    return years

def school_days(terms, holidays):
    return sum((a + datetime.timedelta(n)).weekday() < 5 and (a + datetime.timedelta(n)).isoformat() not in holidays
               for a, b in terms for n in range((b - a).days + 1))

def validate(year, terms, holidays):
    name = f"{year}-{(year + 1) % 100}"
    if len(terms) != 6: raise Problem(f"{name}: found {len(terms)} half terms, expected 6")
    flat = [d for t in terms for d in t]
    if flat != sorted(set(flat)): raise Problem(f"{name}: dates overlap or are out of order")
    # Pupils attend 190 days and staff have 5 training days, so councils publish about 195.
    days = school_days(terms, holidays)
    if not 188 <= days <= 198: raise Problem(f"{name}: adds up to {days} school days, expected about 195")

def bank_holidays():
    events = json.loads(fetch(BANK_HOLIDAYS))["england-and-wales"]["events"]
    dates = sorted(e["date"] for e in events)
    if len(dates) < 16: raise Problem("gov.uk bank holiday list looks too short")
    return dates

def by_year(entry):
    """The saved dates, grouped like the ones just read."""
    years = {}
    for term in entry.get("terms", []):
        a, b = (datetime.date.fromisoformat(term[k]) for k in ("start", "end"))
        years.setdefault(a.year if a.month >= 8 else a.year - 1, []).append((a, b))
    return years

def read_council(council, saved, holidays, this_year, get=fetch):
    """(entry, problems, notes)"""
    url = COUNCILS[council]
    page = get(url)
    years = read_terms(page)
    # Bromley, Southwark and Greenwich give each school year its own page, linked from the others.
    for link, label in re.findall(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page):
        label = " ".join(lines(label))
        linked = urllib.parse.urljoin(url, html.unescape(link)).split("#")[0]
        heading = YEAR.search(label.lstrip(": "))
        if heading and int(heading[1]) >= this_year and int(heading[1]) not in years \
                and urllib.parse.urlparse(linked).netloc == urllib.parse.urlparse(url).netloc:
            for year, terms in read_terms(get(linked)).items(): years.setdefault(year, terms)
    if not any(y >= this_year for y in years): raise Problem("no dates found on the page")
    held = by_year(saved)
    good, problems, notes = {}, [], []
    for year in range(this_year, max([*years, *held]) + 1):
        terms = years.get(year)
        try:
            if terms is None:
                if year not in held: continue
                raise Problem(f"{year}-{(year + 1) % 100}: no longer on the page")
            if isinstance(terms, Problem): raise terms
            validate(year, terms, holidays)
            good[year] = terms
        except Problem as problem:
            if year in held: good[year] = held[year]
            text = f"{problem}. " + ("Kept the saved dates." if year in held else "Left that year out.")
            (problems if year <= this_year + 1 else notes).append(text)
    if this_year not in good: raise Problem("; ".join(problems) or "this school year is missing")
    years = good
    kept = [t for y in sorted(years) for t in years[y]]
    entry = {
        "terms": [{"start": a.isoformat(), "end": b.isoformat()} for a, b in kept],
        "bankHolidays": [h for h in holidays if any(a.isoformat() <= h <= b.isoformat() for a, b in kept)],
    }
    return entry, problems, notes

def update(old, today, get=fetch, holidays=None):
    """(new contents, changes, problems, notes)"""
    this_year = today.year if today.month >= 8 else today.year - 1
    new, changes, problems, notes = json.loads(json.dumps(old)), [], [], []
    holidays = holidays or bank_holidays()
    def attempt(council):
        try: return read_council(council, old.get(council, {}), holidays, this_year, get)
        except (Problem, OSError, ValueError) as error: return error
    with concurrent.futures.ThreadPoolExecutor() as pool: results = dict(zip(COUNCILS, pool.map(attempt, COUNCILS)))
    for council, result in results.items():
        before = old.get(council, {})
        if isinstance(result, Exception):
            problems.append(f"{council}: {result}. Kept the dates checked on {before.get('checkedOn', 'never')}.")
            continue
        result, council_problems, council_notes = result
        problems += [f"{council}: {x}" for x in council_problems]
        notes += [f"{council}: {x}" for x in council_notes]
        def periods(source): return {f"{t['start']} to {t['end']}" for t in source.get("terms", [])}
        def off(source): return {f"bank holiday {h}" for h in source.get("bankHolidays", [])}
        a, b = periods(before) | off(before), periods(result) | off(result)
        past = today.isoformat()
        changes += [f"{council}: added {x}" for x in sorted(b - a)]
        changes += [f"{council}: removed {x}" for x in sorted(a - b) if x.split()[-1] >= past]
        checked = before.get("checkedOn", "never") if council_problems else today.isoformat()
        new[council] = {**result, "checkedOn": checked}
        last = result["terms"][-1]["end"]
        if last < (today + datetime.timedelta(60)).isoformat():
            problems.append(f"{council}: dates run out on {last}, and the next school year isn't on its page yet.")
    return new, changes, problems, notes

def main():
    old = json.loads(FILE.read_text()) if FILE.exists() else {}
    try: new, changes, problems, notes = update(old, datetime.date.today())
    except (Problem, OSError, ValueError, KeyError) as error:
        sys.exit(f"PROBLEM bank holidays: {error}. Nothing was changed.")
    for change in changes: print("CHANGED", change)
    for problem in problems: print("PROBLEM", problem)
    for note in notes: print("NOTE", note)
    for council, entry in new.items(): print(f"{council}: dates to {entry['terms'][-1]['end']}, checked {entry['checkedOn']}")
    if "--check" not in sys.argv:
        FILE.write_text(json.dumps(new, indent=1) + "\n")
    sys.exit(1 if problems else 10 if changes else 0)

if __name__ == "__main__": main()
