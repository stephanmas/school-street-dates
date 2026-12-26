# School term dates

School term dates for Bromley, Lewisham, Croydon, Southwark, Greenwich, Wandsworth, Lambeth, Merton, Sutton, Kingston, Richmond, Hounslow, Ealing, Hillingdon, Hammersmith & Fulham, Kensington & Chelsea, Haringey, Newham, Brent and Islington councils, with the bank holidays that fall inside them, in [`terms.json`](terms.json).

Every Monday `update_terms.py` reads each council's own page and the GOV.UK bank holiday list. A school year is replaced only if:

- every date falls on the weekday the page states
- there are six half terms, in order
- they add up to about 195 school days

Otherwise the previous dates stay and the run fails, so the problem gets noticed. Newham gives its dates only as PDFs, so those are copied by hand, and count as checked while its page lists the same files.

`checkedOn` is the last day a council's dates were fully confirmed.

This is unofficial. Individual schools set their own training days, and some set their own terms, so check with the school. The sources are listed at the top of `update_terms.py`.

    python3 -m unittest                  # tests, no network needed
    python3 update_terms.py --check      # report only
