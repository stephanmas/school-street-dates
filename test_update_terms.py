"""python3 -m unittest     Uses invented pages, so it needs no network."""
import datetime, json, unittest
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

    def test_warns_before_dates_run_out(self):
        self.assertIn("run out on 2027-07-22", run(GOOD, SAVED, datetime.date(2027, 6, 1))[2][0])

if __name__ == "__main__": unittest.main()
