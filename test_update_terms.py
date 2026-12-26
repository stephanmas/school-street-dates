"""python3 -m unittest     Uses invented pages, so it needs no network."""
import datetime, json, re, unittest
import update_terms as u

GOOD = """<h2>School term dates 2026-27</h2><h3>Autumn term</h3>
<p>Wednesday 2 September to Friday 23 October (38 days)</p><p>Half term: Monday 26 October to Friday 30 October</p>
<ul><li>Monday 2 November to Friday 18 December</li></ul>
<p>Term 3: Monday 4 January to Friday 12th February</p><p>Monday 22 February – Thursday 25 March</p>
<p>Easter holiday is Friday 26 March to Friday 9 April</p>
<p>Monday 12 April to Friday 28 May (the early May bank holiday will be taken on 3 May)</p>
<p>Monday 7 June to Thursday 22 July 2027</p>"""
HOLIDAYS = ["2026-08-31", "2026-12-25", "2027-03-26", "2027-05-03", "2027-05-31"]
TODAY = datetime.date(2026, 12, 25)

def run(page, old=None, today=TODAY):
    def get(url):
        if isinstance(page, Exception): raise page
        return page
    return u.update(old or {}, today, get, HOLIDAYS)

EVERY = u.COUNCILS
u.COUNCILS = {c: page for c, page in EVERY.items() if c not in u.BY_HAND and c not in u.UNREAD}
SAVED = run(GOOD)[0]

class Tests(unittest.TestCase):
    def kept(self, page, expect):
        new, changes, problems, _ = run(page, SAVED, datetime.date(2027, 1, 8))
        self.assertEqual({c: new[c]["terms"] for c in new}, {c: SAVED[c]["terms"] for c in SAVED})
        self.assertEqual(changes, [])
        self.assertEqual(len(problems), len(u.COUNCILS))
        self.assertIn(expect, problems[0])
        self.assertEqual(new["bromley"]["checkedOn"], "2026-12-25")     # not passed off as freshly checked

    def test_reads_terms_and_not_holidays(self):
        self.assertEqual(len(SAVED["bromley"]["terms"]), 6)
        self.assertEqual(SAVED["bromley"]["terms"][3], {"start": "2027-02-22", "end": "2027-03-25"})
        self.assertEqual(SAVED["bromley"]["bankHolidays"], ["2027-05-03"])

    def test_reads_a_page_per_year(self):
        """Southwark and Greenwich: the first page only links to the years."""
        year = GOOD.replace("School term dates 2026-27", "Academic year 2026 to 2027")
        pages = {"https://x/dates": '<a href="/dates/2026">Academic year 2026 to 2027</a><h1>Dates</h1>', "https://x/dates/2026": year}
        old, u.COUNCILS = u.COUNCILS, {"southwark": "https://x/dates"}
        try: new, _, problems, _ = u.update({}, TODAY, pages.__getitem__, HOLIDAYS)
        finally: u.COUNCILS = old
        self.assertEqual((len(new["southwark"]["terms"]), problems), (6, []))

    def test_reads_a_table_and_commas(self):
        """Haringey has a cell for each date and links to other years in its menu. Brent has commas, and Islington its own headings."""
        halves = re.findall(r"(?:<p>|<li>)(?:Term 3: )?((?:Mon|Wed)\w+ \d+ \w+) (?:to|–) (\w+ \d+)(?:th)? (\w+)", GOOD)
        def year(month): return 2026 if month in ("September", "October", "November", "December") else 2027
        dates = [(f"{a} {year(a.split()[-1])}", f"{b} {c} {year(c)}") for a, b, c in halves]
        names = [f"{t} term ({h} half)" for t in ("Autumn", "Spring", "Summer") for h in ("first", "second")]
        table = "".join(f"<tr><td>{n}<br>38 term days</td><td>{a}</td><td>{b}</td></tr><tr><td>Half term holiday</td><td>Monday 26 October 2026</td><td>Friday 30 October 2026</td></tr>"
                        for n, (a, b) in zip(names, dates))
        haringey = f'<h1>School term dates 2026 to 2027</h1><a href="/2027">Term dates 2027 to 2028</a>{table}'
        brent = "<p>The 2026/27 term and holiday dates below are for community schools only.</p>" + "".join(
            f"<p>First Half of Autumn Term: {a.replace(' ', ', ', 1)} - {b.replace(' ', ', ', 1)}</p>" for a, b in dates)
        islington = "<h2>2026/2027 academic year</h2>" + "".join(f"<p>{a} to {b}</p>" for a, b in dates)
        pages = {"https://x/dates": '<a href="/dates/2026">Term dates 2026 to 2027</a>', "https://x/dates/2026": haringey, "https://x/b": brent, "https://x/i": islington}
        old, u.COUNCILS = u.COUNCILS, {"haringey": "https://x/dates", "brent": "https://x/b", "islington": "https://x/i"}
        try: new, _, problems, _ = u.update({}, TODAY, pages.__getitem__, HOLIDAYS)
        finally: u.COUNCILS = old
        self.assertEqual(([c["terms"] for c in new.values()], problems), ([SAVED["bromley"]["terms"]] * 3, []))

    def test_dates_copied_by_hand(self):
        """Newham's are in PDFs: checked while its page lists the same files, and a problem once it doesn't."""
        saved, day = {"newham": {**SAVED["bromley"], "checkedOn": "2026-12-25"}}, datetime.date(2027, 1, 8)
        same = "".join(f'<a href="{f}">Dates</a>' for f in u.BY_HAND["newham"])
        old, u.COUNCILS = u.COUNCILS, {"newham": EVERY["newham"]}
        try:
            new, changes, problems, _ = u.update(saved, day, lambda url: same, HOLIDAYS)
            self.assertEqual((new["newham"], changes, problems), ({**saved["newham"], "checkedOn": "2027-01-08"}, [], []))
            new, changes, problems, _ = u.update(saved, day, lambda url: same + '<a href="/downloads/file/1/new">Dates</a>', HOLIDAYS)
            self.assertEqual((new, changes, len(problems)), (saved, [], 1))
        finally: u.COUNCILS = old

    def test_reads_tower_hamlets(self):
        """Its Christmas and Easter breaks are not terms, and its impossible last day is replaced until the council corrects it."""
        page = "".join(f"<p>{x}</p>" for x in """School term dates 2026 to 2027|Term 1|Wednesday 2 September 2026 to Friday 23 October 2026 (38 days)|Half term
            |Monday 26 October 2026 to Friday 30 October 2026|Term 2|Monday 2 November 2026 to Friday 18 December 2026|Christmas Break
            |Monday 21 December 2026 to Friday 1 January 2027|Term 3|Monday 4 January 2027 to Friday 12 February 2027|Half term
            |Monday 15 February 2027 to Friday 19 February 2027|Term 4|Monday 22 February 2027 to Thursday 25 March 2027|Easter Break
            |Monday 29 March 2027 to Friday 9 April 2027|Term 5|Monday 12 April 2027 to Friday 28 May 2027|Half term|Monday 31 May 2027 to Friday 4 June 2027
            |Term 6|Monday 7 June 2027 to Tuesday 25 July 2027 (37 days)|Summer Break|From Monday 26 July 2027""".split("|"))
        old, u.COUNCILS = u.COUNCILS, {"towerhamlets": "https://x"}
        try: new, _, problems, _ = u.update({}, TODAY, lambda url: page, HOLIDAYS)
        finally: u.COUNCILS = old
        terms = new["towerhamlets"]["terms"]
        self.assertEqual((len(terms), terms[0]["end"], terms[2]["start"], terms[5]["end"], problems), (6, "2026-10-23", "2027-01-04", "2027-07-23", []))

    def test_sites_that_turn_programs_away(self):
        """Never fetched. The day a person copied them stays, and it is a problem once they are about to run out."""
        saved = {"camden": {**SAVED["bromley"], "checkedOn": "2026-12-26"}}
        def never(url): raise AssertionError("fetched " + url)
        old, u.COUNCILS = u.COUNCILS, {"camden": EVERY["camden"]}
        try:
            self.assertEqual(u.update(saved, datetime.date(2027, 1, 8), never, HOLIDAYS), (saved, [], [], []))
            self.assertEqual(len(u.update(saved, datetime.date(2027, 6, 20), never, HOLIDAYS)[2]), 1)
        finally: u.COUNCILS = old

    def test_reads_hackney_and_waltham_forest(self):
        """Hackney names a term's three dates on a row above them. Waltham Forest and Redbridge have more words in "Half term"."""
        terms = [("Wednesday 2 September 2026", "Monday 26 October", "Friday 30 October 2026", "Friday 18 December 2026"),
                 ("Monday 4 January 2027", "Monday 15 February", "Friday 19 February 2027", "Thursday 25 March 2027"),
                 ("Monday 12 April 2027", "Monday 31 May", "Friday 4 June 2027", "Thursday 22 July 2027")]
        hackney = "<h2>School calendar for 2026/27</h2>" + "".join(
            f"<tr><th>Start of term</th><th>Half term</th><th>End of term</th></tr><tr><td>{a}</td><td>{b} to {c}</td><td>{d}</td></tr><p>Total days: 73</p>" for a, b, c, d in terms)
        def forest(words): return "<h2>Dates for 2026 to 2027</h2>" + "".join(f"<p>{a} to {d}</p><p>{words} {b} to {c}</p>" for a, b, c, d in terms)
        pages = {"https://x/h": hackney, "https://x/w": forest("Half-term holiday"), "https://x/r": forest("Half term break:")}
        old, u.COUNCILS = u.COUNCILS, {"hackney": "https://x/h", "walthamforest": "https://x/w", "redbridge": "https://x/r"}
        try: new, _, problems, _ = u.update({}, TODAY, pages.__getitem__, HOLIDAYS)
        finally: u.COUNCILS = old
        self.assertEqual(([c["terms"] for c in new.values()], problems), ([SAVED["bromley"]["terms"]] * 3, []))

    def test_reads_first_and_last_days(self):
        """Lambeth puts the label and the date on lines of their own. Wandsworth gives whole terms and the half term inside."""
        ends = re.findall(r"(?:<p>|<li>)(?:Term 3: )?((?:Mon|Wed)\w+ \d+ \w+) (?:to|–) (\w+ \d+)(?:th)? (\w+)", GOOD)
        lambeth = "<h2>School term dates 2026 to 2027</h2>" + "".join(
            f"<h3>Term {n}</h3><dt>Start date</dt><br>{a}<br>Finish date<br>{b} {c}<br>Holiday<br>Monday 26 October 2026 to Friday 30 October 2026" for n, (a, b, c) in enumerate(ends))
        whole = """<h2>2026/2027</h2><p>First day: Wednesday 2 September 2026</p><p>Last day: Friday 18 December 2026</p>
<p>Half term: Monday 26 October 2026 to Friday 30 October 2026</p>
<p>First day: Monday 4 January 2027</p><p>Last day: Thursday 25 March 2027</p><p>Half term: Monday 15 February to Friday 19 February</p>
<p>First day: Monday 12 April 2027</p><p>Last day: Thursday 22 July 2027</p><p>Half term: Monday 31 May to Friday 4 June</p>
<p>Bank holiday: Monday 4 May 2027</p>"""
        # Merton heads each term and not the year. Sutton gives the half term before the last day, without weekdays.
        merton = re.sub("<h2>.*?</h2>", "<h2>Autumn Term 2026</h2>", whole).replace("<p>First day: Monday 4", "<h2>Spring Term 2027</h2><p>First day: Monday 4") \
            .replace("<p>First day: Monday 12", "<h2>Summer Term 2027</h2><p>First day: Monday 12")
        sutton = """<h2>Term dates for academic year 2026 to 2027</h2><h3>Autumn term 2026</h3><p>First day: Wednesday 2 September 2026</p>
<p>Half-term: 26 October 2026 to 31 October 2026</p><p>Last day: Friday 18 December 2026</p>
<h3>Spring term 2027</h3><p>First day: Monday 4 January 2027</p><p>Half-term: 15 February to 19 February 2027</p><p>Last day: Thursday 25 March 2027</p>
<h3>Summer term 2027</h3><p>First day: Monday 12 April 2027</p><p>Half-term: 31 May to 4 June 2027</p><p>Last day: Thursday 22 July 2027</p>"""
        # Hounslow gives whole terms on one line, Ealing and Hammersmith & Fulham have other labels, and Hillingdon heads calendar years.
        hounslow = """<h2>School term dates for 2026/27</h2><p>Wednesday 2 September to Friday 18 December 2026 (73 days)</p>
<p>Half term: Monday 26 October to Friday 30 October 2026</p><p>Monday 4 January to Thursday 25 March 2027</p><p>Half term: Monday 15 February to Friday 19 February 2027</p>
<p>Monday 12 April to Thursday 22 July 2027</p><p>Half term: Monday 31 May to Friday 4 June 2027</p>"""
        ealing = re.sub("<h2>.*?</h2>", "<h1>Academic year 2026/27</h1>", whole).replace("First day", "Start of term").replace("Last day", "End of term")
        hammersmith = re.sub("<h2>.*?</h2>", "<h2>Term and holiday dates for 2026-27</h2>", whole).replace("First day:", "Starts<br>").replace("Last day:", "Ends<br>").replace("Half term:", "Half term<br>")
        hillingdon = """<h2>2026</h2><h3>Autumn term</h3><p>Term starts<br>Wednesday 2 September</p><p>Half term<br>Monday 26 to Friday 30 October</p><p>End of term<br>Friday 18 December</p>
<h2>2027</h2><h3>Spring term</h3><p>Term starts<br>Monday 4 January</p><p>Half term<br>Monday 15 to Friday 19 February</p><p>End of term<br>Thursday 25 March</p>
<h3>Summer term</h3><p>Term starts<br>Monday 12 April</p><p>Half term<br>Monday 31 May to Friday 4 June</p><p>End of term<br>Thursday 22 July</p>"""
        for page in (lambeth, whole, merton, sutton, hounslow, ealing, hammersmith, hillingdon):
            new, _, problems, _ = run(page)
            self.assertEqual((new["lambeth"]["terms"], problems), (SAVED["lambeth"]["terms"], []))
        self.kept(whole.replace("Monday 26 October 2026", "Tuesday 27 October 2026"), "not whole weeks")
        self.kept(sutton.replace("26 October 2026 to", "27 October 2026 to"), "not whole weeks")
        self.kept(whole.replace("<p>First day: Monday 4 January 2027</p>", ""), "no first day")

    def test_same_page_again_is_no_change(self):
        new, changes, problems, _ = run(GOOD, SAVED, datetime.date(2027, 1, 8))
        self.assertEqual((changes, problems, new["bromley"]["checkedOn"]), ([], [], "2027-01-08"))

    def test_a_moved_date_is_picked_up(self):
        new, changes, problems, _ = run(GOOD.replace("Thursday 22 July", "Wednesday 21 July"), SAVED)
        self.assertEqual(new["lewisham"]["terms"][5]["end"], "2027-07-21")
        self.assertEqual((len(changes), problems), (2 * len(u.COUNCILS), []))

    def test_wrong_weekday(self): self.kept(GOOD.replace("Friday 23 October", "Friday 24 October"), "really a Saturday")
    def test_wrong_year(self): self.kept(GOOD.replace("July 2027", "July 2026"), "the page says 2026")
    def test_missing_term(self): self.kept(GOOD.replace("<li>Monday 2 November to Friday 18 December</li>", ""), "found 5")
    def test_impossible_length(self): self.kept(GOOD.replace("Friday 12th February", "Friday 15 January"), "school days")
    def test_page_redesigned(self): self.kept("<h1>Page not found</h1>", "no dates found")
    def test_site_down(self): self.kept(OSError("timed out"), "timed out")

    def test_a_bad_far_year_does_not_block_this_one(self):
        far = "<h2>School term dates 2029-30</h2><p>Monday 3 September to Friday 18 October 2029</p>"
        new, _, problems, notes = run(GOOD + far)
        self.assertEqual((len(new["bromley"]["terms"]), problems, len(notes)), (6, [], len(u.COUNCILS)))

    def test_nothing_after_a_missing_year(self):
        later = """<h2>School term dates for 2027/28</h2><p>Monday 4 January to Friday 31 March 2028</p>
<h2>School term dates for 2028/29</h2><p>Friday 1 September to Friday 20 October 2028</p><p>Monday 30 October to Friday 15 December 2028</p>
<p>Tuesday 2 January to Friday 9 February 2029</p><p>Monday 19 February to Thursday 29 March 2029</p>
<p>Monday 16 April to Friday 25 May 2029</p><p>Monday 4 June to Tuesday 24 July 2029</p>"""
        new, _, problems, _ = run(GOOD + later)
        self.assertEqual((len(new["bromley"]["terms"]), len(problems)), (6, len(u.COUNCILS)))

    def test_warns_before_dates_run_out(self):
        self.assertIn("run out on 2027-07-22", run(GOOD, SAVED, datetime.date(2027, 6, 1))[2][0])

if __name__ == "__main__": unittest.main()
