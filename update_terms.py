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
    "wandsworth": "https://www.wandsworth.gov.uk/schools-and-admissions/schools/school-term-dates/",
    "lambeth": "https://www.lambeth.gov.uk/schools-education/school-term-holiday-dates",
    "merton": "https://www.merton.gov.uk/education-and-learning/schools/school-term-dates-and-holidays",
    "sutton": "https://www.sutton.gov.uk/schools-and-learning/school-admissions/school-term-dates",
    "hounslow": "https://www.hounslow.gov.uk/schools-colleges/school-term-dates",
    "ealing": "https://www.ealing.gov.uk/info/201123/your_child_at_school/119/term_and_holiday_dates/2/",
    "hillingdon": "https://pre.hillingdon.gov.uk/schools-education/school-term-dates",
    "hammersmith": "https://www.lbhf.gov.uk/children-and-young-people/schools-and-colleges/school-term-and-holiday-dates",
    "kensington": "https://www.rbkc.gov.uk/children-and-education/school-admissions/school-term-and-holiday-dates",
    # Achieving for Children runs the schools of both.
    "kingston": "https://kr.afcinfo.org.uk/pages/community-information/information-and-advice/school-admissions/school-term-dates",
    "haringey": "https://haringey.gov.uk/schools-learning/schools/school-term-dates",
    "brent": "https://www.brent.gov.uk/termdates",
    "islington": "https://www.islington.gov.uk/children-and-families/schools/term-and-holiday-dates",
    "newham": "https://www.newham.gov.uk/downloads/download/2922/school-term-and-holiday-dates",
    "hackney": "https://education.hackney.gov.uk/content/check-school-term-dates",
    "walthamforest": "https://www.walthamforest.gov.uk/schools-education-and-learning/school-term-and-closure-dates/school-holiday-and-term-dates",
    "redbridge": "https://www.redbridge.gov.uk/schools/school-holidays-and-term-dates",
    "barnet": "https://www.barnet.gov.uk/schools-and-education/school-term-and-holiday-dates",
    "camden": "https://www.camden.gov.uk/term-dates",
    "enfield": "https://www.enfield.gov.uk/services/children-and-education/term-dates",
    "richmond": "https://kr.afcinfo.org.uk/pages/community-information/information-and-advice/school-admissions/school-term-dates",
    # Westminster sets its dates together with Kensington & Chelsea, and gives them only as PDFs.
    "westminster": "https://www.rbkc.gov.uk/children-and-education/school-admissions/school-term-and-holiday-dates",
    # The City publishes none. The one school with a School Street there, Charterhouse Square, is private, and all of its terms fall inside these.
    "city": "https://www.rbkc.gov.uk/children-and-education/school-admissions/school-term-and-holiday-dates",
    "towerhamlets": "https://www.towerhamlets.gov.uk/lgnl/education_and_learning/schools/term_and_holiday_dates.aspx",
    "harrow": "https://www.harrow.gov.uk/schools-learning/school-term-dates",
    "barking": "https://www.lbbd.gov.uk/school-term-dates-and-planned-closures",
    "havering": "https://www.havering.gov.uk/downloads/download/173/term-dates",
}
# These give their dates only in PDFs, which a person has copied into terms.json. They count as checked while the page lists the same files.
BY_HAND = {
    "barking": ["https://www.lbbd.gov.uk/sites/default/files/2026-07/LBBD%20Schools%20Term%20Dates%20Calendar%202027-28%20FINAL.pdf",
                "https://www.lbbd.gov.uk/sites/default/files/2025-07/LBBD%202026%20-%202027%20-%20LBBD%20term%20dates%20calendar%20-%20Final%2014%20July%202025.pdf"],
    "havering": ["/downloads/file/7028/term-dates-2026-2027", "/downloads/file/7346/term-dates-2027-2028"],
    "newham": ["/downloads/file/11386/school-term-and-holiday-dates-calendar-2027-2028", "/downloads/file/8985/school-term-and-holiday-dates-calendar-2026-2027"]}
# Older years on those pages, which don't matter
OLD = re.compile(r"2025-2026|2025\.26|2024|2023|202223|/2022-|childcare")
# A slip on a page, and what is used until the council corrects it. 25 July 2027 is a Sunday, and the same page starts the holiday on Monday the 26th.
SLIPS = {"towerhamlets": ("Tuesday 25 July 2027", "Friday 23 July 2027")}
# These three sites turn programs away, so nothing here asks them. A person copies the dates, and "checkedOn" stays at the day they did.
UNREAD = {"barnet", "camden", "enfield"}
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
MONTHS = "January February March April May June July August September October November December".split()

DATE = rf"({'|'.join(DAYS)})\s*(\d{{1,2}})(?:st|nd|rd|th)?\s+({'|'.join(MONTHS)})(?:\s+(20\d\d))?"
# Anchored at the start of the line, so "Half term: Monday ..." and "Easter holiday is ..." don't match.
TERM = re.compile(rf"^(?:Term \d\s*:?\s*)?{DATE}\s*(?:to|-|–|—)\s*{DATE}", re.I)
YEAR = re.compile(r"^(?:School calendar for |Dates for |(?:The )?(?=20\d\d/(?:20)?\d\d (?:academic year$|term and holiday dates\b))|(?:Determined )?(?:School )?terms?(?: and holiday)? dates(?: for(?: academic year)?)?\s+|Academic year\s+)(20\d\d)\s*(?:to|/|-|–)\s*(?:20)?(\d\d)\b", re.I)
SEASON = re.compile(r"^(Autumn|Spring|Summer) term (20\d\d)$", re.I)    # Merton has no heading for the school year
CALENDAR_YEAR, BARE_SEASON = re.compile(r"^20\d\d$"), re.compile(r"^\W*(Autumn|Spring|Summer) term$", re.I)      # Hillingdon
PLAIN_YEAR = re.compile(r"^(20\d\d)/(?:20)?(\d\d)$")       # Wandsworth's headings
# Lambeth, Wandsworth, Merton, Sutton, Ealing, Hillingdon and Hammersmith & Fulham give the two ends of a term on lines of their own. All but Lambeth's have the half
# term inside, given after the last day or, in Sutton, before it and without weekdays.
FIRST = re.compile(rf"^(?:First day|Start date|Start of term|Term starts|Starts)\s*:?\s*{DATE}$", re.I)
LAST = re.compile(rf"^(?:Last day|Finish date|End of term|Ends)\s*:?\s*{DATE}$", re.I)
# Haringey has a table, so each date is on a line of its own after the name of its half term.
BREAK = re.compile(r"^(?:Christmas|Easter|Summer) break$", re.I)       # Tower Hamlets has a line for each, with its dates on the next
CELL, ROW = re.compile(rf"^{DATE}$", re.I), re.compile(r"^(?:Autumn|Spring|Summer) term \((?:first|second) half\)$", re.I)
LABEL = re.compile(r"^(?:First day|Start date|Last day|Finish date|Term starts|End of term|Starts|Ends|Half term)\s*:?$", re.I)
DAY = DATE.replace(r")\s*(\d", r")?\s*(\d", 1)
HALF = re.compile(rf"^Half[ -]term(?: break| holiday)?\s*:?\s*{DAY}\s*(?:to|-|–|—)\s*{DAY}", re.I)

# "Monday 26 to Friday 30 October"
ONE_MONTH = re.compile(rf"\b((?:{'|'.join(DAYS)}) \d{{1,2}}) (to (?:{'|'.join(DAYS)}) \d{{1,2}} ({'|'.join(MONTHS)}))\b", re.I)

class Problem(Exception): pass

def fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; school-streets-prototype/0.1)", "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"})
    with urllib.request.urlopen(request, timeout=30) as reply: return reply.read().decode("utf-8", "replace")

def lines(page):
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", page)
    page = re.sub(r"(?i)<(?:/?(?:p|li|h\d|tr|td|th|div|ul|ol|table|section)|br)\b[^>]*>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    return [l for l in (re.sub(r"\s+", " ", l).strip() for l in text.split("\n")) if l]

def rows(page):
    """The page's lines, with a table's two dates put on one line: "Monday 2 November 2026 to Friday 18 December 2026" """
    out, dates = [], None
    for i, line in enumerate(page):
        if i and BREAK.match(page[i - 1]): continue
        if ROW.match(line): dates = []
        elif dates is not None and CELL.match(line):
            dates.append(line)
            if len(dates) < 2: continue
            line, dates = " to ".join(dates), None
        out.append(line)
    # Hackney has a table with the three names on a row of their own, above their dates.
    heads = ["Start of term", "Half term", "End of term"]
    for i in range(len(out) - 5):
        if out[i:i + 3] == heads: out[i:i + 6] = [f"{h} {d}" for h, d in zip(heads, out[i + 3:i + 6])] + [""] * 3
    return out

def read_date(weekday, day, month, year, school_year):
    month = [m.lower() for m in MONTHS].index(month.lower()) + 1
    expected = school_year if month >= 8 else school_year + 1
    label = f"{weekday or ''} {day} {MONTHS[month - 1]} {expected}".strip()
    if year and int(year) != expected: raise Problem(f"{label}: the page says {year}")
    try: date = datetime.date(expected, month, int(day))
    except ValueError: raise Problem(f"{label} does not exist")
    if weekday and DAYS[date.weekday()].lower() != weekday.lower():
        raise Problem(f"{label} is really a {DAYS[date.weekday()]}")
    return date

def split(term, off, back, line):
    """The two halves of a term around its half term"""
    start, end = term
    # Hammersmith & Fulham starts the May half term after its bank holiday, the last Monday in May.
    if off.weekday() == 1 and (off - datetime.timedelta(1)).month == 5 and (off + datetime.timedelta(6)).month == 6: off -= datetime.timedelta(1)
    # Sutton sometimes counts the Saturday in.
    if not (start < off <= back < end and off.weekday() == 0 and back.weekday() >= 4):
        raise Problem(f"{line!r} is not whole weeks inside its term")
    return [(start, off - datetime.timedelta(3)), (back + datetime.timedelta(7 - back.weekday()), end)]

def read_terms(page):
    """{first year of school year: [(start, end), ...], or the Problem with it}"""
    years, current, first, half, whole, label, calendar = {}, None, None, None, False, "", None
    page = rows(lines(page))
    # Where terms have labelled first and last days, a bare "Monday ... to Friday ..." is a holiday.
    labelled = any(LABEL.match(l) and not re.match("half", l, re.I) or FIRST.match(l) for l in page)
    term = (FIRST, LAST, HALF) if labelled else (TERM, HALF)
    for line in page:
        if LABEL.match(line):
            label = line
            continue
        line, label = f"{label} {line}".strip(), ""
        if heading := YEAR.match(line) or PLAIN_YEAR.match(line):
            current, first, whole = int(heading[1]), None, False
            if (current + 1) % 100 != int(heading[2]): raise Problem(f"odd heading: {line!r}")
            continue
        if season := SEASON.match(line):
            current, first, whole = int(season[2]) - (season[1].lower() != "autumn"), None, False
            continue
        if CALENDAR_YEAR.match(line): calendar = int(line)
        if calendar and (season := BARE_SEASON.match(line)):
            current, first, whole = calendar - (season[1].lower() != "autumn"), None, False
            continue
        line = re.sub(rf"({'|'.join(DAYS)}),", r"\1", line)       # Brent has "Monday, 25 October 2027"
        line = re.sub(r"^(?:First|Second) Half of \w+ Term\s*:\s*", "", re.sub(r"^Half-Term\s*:?\s*School Holidays\s*:?", "Half term:", line, flags=re.I), flags=re.I)
        line = ONE_MONTH.sub(r"\1 \3 \2", re.sub(r"(\d)& ", r"\1 ", line))     # Kensington & Chelsea has "Friday 12& February"
        found = next((m for m in (p.match(line) for p in term) if m), None)
        if not found or not current: continue
        g, kind = found.groups(), found.re
        if kind is HALF and labelled and not whole and not first: continue         # only a note: the terms are already given as halves
        terms = years.setdefault(current, [])
        if isinstance(terms, Problem): continue
        try:
            if kind is TERM: terms.append((read_date(*g[:4], current), read_date(*g[4:], current)))
            elif kind is FIRST: first, half, whole = read_date(*g, current), None, False
            elif kind is LAST:
                if not first: raise Problem(f"{line!r} has no first day before it")
                ends = first, read_date(*g, current)
                terms += split(ends, *half) if half else [ends]
                first, half, whole = None, None, not half
            else:
                if not labelled and not terms: continue
                off = read_date(*g[:4], current), read_date(*g[4:], current), line
                if first: half = off
                elif not labelled and not terms[-1][0] < off[0] <= off[1] < terms[-1][1]: pass     # a note between two halves
                else: terms += split(terms.pop(), *off)
                whole = False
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
    if council in UNREAD:
        for year, terms in by_year(saved).items(): validate(year, terms, holidays)
        if this_year not in by_year(saved): raise Problem("this school year is missing, and its dates need copying by hand")
        return {k: v for k, v in saved.items() if k != "checkedOn"}, [], []
    page = get(url)
    if council in SLIPS: page = page.replace(*SLIPS[council])
    if council in BY_HAND:
        listed = {f for f in re.findall(r'href="([^"]*(?:/downloads/file/|\.pdf)[^"]*)"', page) if not OLD.search(f)}
        if listed != set(BY_HAND[council]): raise Problem("the PDFs on its page have changed, so its dates need copying again")
        held = by_year(saved)
        if this_year not in held: raise Problem("this school year is missing")
        for year, terms in held.items(): validate(year, terms, holidays)
        return {**saved, "bankHolidays": [h for h in holidays if any(t["start"] <= h <= t["end"] for t in saved["terms"])]}, [], []
    years = read_terms(page)
    # Bromley, Southwark, Greenwich and Haringey give each school year its own page, linked from the others.
    for link, label in re.findall(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page):
        label = " ".join(lines(label))
        linked = urllib.parse.urljoin(url, html.unescape(link)).split("#")[0]
        heading = YEAR.search(label.lstrip(": "))
        if heading and int(heading[1]) >= this_year and int(heading[1]) not in years \
                and urllib.parse.urlparse(linked).netloc == urllib.parse.urlparse(url).netloc:
            # Haringey's list every year in their menus, so links there aren't headings.
            for year, terms in read_terms(re.sub(r"(?is)<a\b.*?</a>", "", get(linked))).items(): years.setdefault(year, terms)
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
    # A year left out must not look like one long holiday, so nothing after it is used either.
    years = {y: good[y] for y in good if all(z in good for z in range(this_year, y))}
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
        checked = before.get("checkedOn", today.isoformat()) if council_problems or council in UNREAD else today.isoformat()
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
