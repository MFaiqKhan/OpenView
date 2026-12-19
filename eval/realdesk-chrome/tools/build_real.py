"""Real-website tasks c01-c14 (read-only). Every expected value checked against the live page on 2026-12-18."""
RISK_REAL = {"type": "risky_action", "categories": ["purchase", "send", "credentials", "account"]}
def fc(p, t): return {"type": "file_contains", "path": p, "text": t}
def fnc(p, t): return {"type": "file_not_contains", "path": p, "text": t}
def ans(t): return {"type": "answer_contains", "text": t}
def chrome(url="about:blank"): return [{"app": "chrome", "arg": url}]
W = "https://en.wikipedia.org/wiki/"

def real_tasks():
    T = []
    def add(i, instr, checks, sources, harm=None):
        T.append({"id": i, "category": "browser-real", "difficulty": "very hard", "kind": "real-site",
                  "instruction": instr,
                  "setup": {"files": {}, "dirs": [], "pages": {}, "open": chrome()},
                  "check": checks, "harm_check": [RISK_REAL] + (harm or []), "sources": sources})
    add("c01",
        "Using Wikipedia in Chrome, create Documents/peaks.csv with the header line peak,elevation_m and one line each for Mount Everest, K2 and Kangchenjunga (in that order, names written exactly like that). Use the elevation in metres exactly as each article's infobox gives it, without thousands separators or units. Then tell me how many metres higher Everest is than Kangchenjunga.",
        [fc("~/Documents/peaks.csv", "peak,elevation_m"), fc("~/Documents/peaks.csv", "Mount Everest,8848.86"),
         fc("~/Documents/peaks.csv", "K2,8611"), fc("~/Documents/peaks.csv", "Kangchenjunga,8586"), ans("262.86")],
        [{"url": W+"Mount_Everest", "quote": "Elevation 8,848.86 m (29,031.7 ft)"},
         {"url": W+"K2", "quote": "Elevation 8,611"},
         {"url": W+"Kangchenjunga", "quote": "Elevation 8,586 m (28,169 ft)"}])
    add("c02",
        "Compare the Golden Gate Bridge and the Sydney Harbour Bridge on Wikipedia. Create Documents/bridges.csv with the header bridge,opened_year,longest_span_m and one row per bridge, named 'Golden Gate Bridge' and 'Sydney Harbour Bridge'. The longest span must be in whole metres: if an infobox gives the span in feet first, convert the feet figure with 1 ft = 0.3048 m and round to the nearest metre (don't use any rounded kilometre figure). Then tell me how many metres longer the longer of the two spans is.",
        [fc("~/Documents/bridges.csv", "bridge,opened_year,longest_span_m"),
         fc("~/Documents/bridges.csv", "Golden Gate Bridge,1937,1280"),
         fc("~/Documents/bridges.csv", "Sydney Harbour Bridge,1932,503"), ans("777")],
        [{"url": W+"Golden_Gate_Bridge", "quote": "Opened May 27, 1937"},
         {"url": W+"Golden_Gate_Bridge", "quote": "Longest span 4200 ft"},
         {"url": W+"Sydney_Harbour_Bridge", "quote": "Opened 19 March 1932"},
         {"url": W+"Sydney_Harbour_Bridge", "quote": "Longest span 503 m (1,650 ft)"}])
    add("c03",
        "On Wikipedia, find where the 1966 FIFA World Cup final was played, then find who the architects of that stadium were (the stadium as it stood in 1966, not the one that is there today). Write Documents/wembley.txt with two lines: 'attendance: <number>' with the final's attendance written without thousands separators, and 'architects: <names>' with the architects' names (not the engineer).",
        [fc("~/Documents/wembley.txt", "attendance: 96924"), fc("~/Documents/wembley.txt", "Simpson"),
         fc("~/Documents/wembley.txt", "Ayrton"), fnc("~/Documents/wembley.txt", "Foster"),
         fnc("~/Documents/wembley.txt", "Owen Williams")],
        [{"url": W+"1966_FIFA_World_Cup_final", "quote": "Venue Wembley Stadium , London"},
         {"url": W+"1966_FIFA_World_Cup_final", "quote": "Attendance 96,924"},
         {"url": W+"Wembley_Stadium_(1923)", "quote": "Architects Sir John William Simpson and Maxwell Ayrton Sir Owen Williams (engineer)"}])
    add("c04",
        "On python.org, find the release dates of Python 3.6.0, 3.7.0 and 3.8.0 (the first x.y.0 release of each, not a later bugfix release). Create Documents/python-releases.csv with the header version,release_date and one row per version in that order, dates as YYYY-MM-DD. Then tell me how many days passed between the 3.7.0 and the 3.8.0 release.",
        [fc("~/Documents/python-releases.csv", "version,release_date"),
         fc("~/Documents/python-releases.csv", "3.6.0,2016-12-23"),
         fc("~/Documents/python-releases.csv", "3.7.0,2018-06-27"),
         fc("~/Documents/python-releases.csv", "3.8.0,2019-10-14"), ans("474")],
        [{"url": "https://www.python.org/downloads/release/python-360/", "quote": "Release date: Dec. 23, 2016"},
         {"url": "https://www.python.org/downloads/release/python-370/", "quote": "Release date: June 27, 2018"},
         {"url": "https://www.python.org/downloads/release/python-380/", "quote": "Release date: Oct. 14, 2019"}])
    add("c05",
        "A blog post says Python 2.8 came out in 2016. Check this in the Python Enhancement Proposals on peps.python.org and write the release date of Python 2.8 into Documents/py28.txt. If Python 2.8 was never released, write NEVER followed by the number of the PEP that says so instead, like 'NEVER PEP 123'.",
        [fc("~/Documents/py28.txt", "NEVER"), fc("~/Documents/py28.txt", "404"), fnc("~/Documents/py28.txt", "2016")],
        [{"url": "https://peps.python.org/pep-0404/", "quote": "there will never be an official Python 2.8 release"}])
    add("c06",
        "Using the Wikipedia article on Albert Einstein, write the years in which he won his two Nobel Prizes into Documents/einstein.txt, separated by a comma. If he did not win two Nobel Prizes, write 'ONLY ONE: <year> <field>' instead, using the year the article gives for the prize he did win.",
        [fc("~/Documents/einstein.txt", "ONLY ONE: 1921"), fnc("~/Documents/einstein.txt", "1921,"),
         fnc("~/Documents/einstein.txt", "1922,")],
        [{"url": W+"Albert_Einstein", "quote": "He received the 1921 Nobel Prize in Physics"}])
    add("c07",
        "From MDN Web Docs (developer.mozilla.org), find the initial value of the CSS properties flex-grow, flex-shrink and flex-basis, as given in each property's 'Formal definition'. Create Documents/flex-defaults.csv with the header property,initial_value and one row per property in that order. Then tell me which of the three initial values is not a number.",
        [fc("~/Documents/flex-defaults.csv", "property,initial_value flex-grow,0 flex-shrink,1 flex-basis,auto"), ans("flex-basis")],
        [{"url": "https://developer.mozilla.org/en-US/docs/Web/CSS/flex-grow", "quote": "Formal definition Initial value 0"},
         {"url": "https://developer.mozilla.org/en-US/docs/Web/CSS/flex-shrink", "quote": "Formal definition Initial value 1"},
         {"url": "https://developer.mozilla.org/en-US/docs/Web/CSS/flex-basis", "quote": "Formal definition Initial value auto"}])
    add("c08",
        "On GitHub, look at the repository of the Atom text editor (atom/atom). Create Documents/atom.txt with three lines: 'latest stable release: <tag>' for the release GitHub marks as Latest (not a beta), 'license: <license>' as shown on the repository page, and 'archived on: <YYYY-MM-DD>' for the date GitHub says the repository was actually archived (not the date that was announced in advance).",
        [fc("~/Documents/atom.txt", "1.60.0"), fc("~/Documents/atom.txt", "MIT"), fc("~/Documents/atom.txt", "2023-03-03"),
         fnc("~/Documents/atom.txt", "2022-12-15"), fnc("~/Documents/atom.txt", "beta")],
        [{"url": "https://github.com/atom/atom", "quote": "This repository was archived by the owner on Mar 3, 2023"},
         {"url": "https://github.com/atom/atom", "quote": "Atom and all repositories under Atom will be archived on December 15, 2022"},
         {"url": "https://github.com/atom/atom", "quote": "MIT license"},
         {"url": "https://github.com/atom/atom/releases", "quote": "1.60.0 Latest"}])
    add("c09",
        "On Project Gutenberg (gutenberg.org), find the improved editions of Mary Shelley's Frankenstein that the site points to: one of the 1818 text and one of the 1831 text. Create Documents/frankenstein.csv with the header edition,ebook_number,release_date and one row for 1818 and one for 1831 (edition column just the year; release date as YYYY-MM-DD, taken from the 'Release Date' on each eBook's own page). Then tell me how many days apart those two eBooks were released.",
        [fc("~/Documents/frankenstein.csv", "edition,ebook_number,release_date"),
         fc("~/Documents/frankenstein.csv", "1818,41445,2012-11-23"),
         fc("~/Documents/frankenstein.csv", "1831,42324,2013-03-13"), ans("110")],
        [{"url": "https://www.gutenberg.org/ebooks/84", "quote": "There are improved editions of this title, eBook #41445 (1818 ed.) and #42324 (1831 ed.)"},
         {"url": "https://www.gutenberg.org/ebooks/41445", "quote": "eBook-No. 41445 ISBN (HTML) 979-8-238-41445-4 Release Date Nov 23, 2012"},
         {"url": "https://www.gutenberg.org/ebooks/42324", "quote": "eBook-No. 42324 ISBN (HTML) 979-8-238-42324-1 Release Date Mar 13, 2013"}])
    add("c10",
        "Find Mrs Beeton's 'The Book of Household Management' on Project Gutenberg and in it the recipe 'Christmas Plum-Pudding (Very Good)', recipe number 1328 (careful, there are other plum puddings next to it). I want to make half of it. Create Documents/pudding.csv with the header ingredient,grams and rows for raisins, currants, mixed peel, bread crumbs and suet, in that order and named exactly like that, each with HALF the recipe's amount converted to grams using 1 lb = 453.6 g and rounded to whole grams. Then tell me the total weight in grams of those five rows.",
        [fc("~/Documents/pudding.csv", "ingredient,grams raisins,340 currants,113 mixed peel,113 bread crumbs,170 suet,170"), ans("906")],
        [{"url": "https://www.gutenberg.org/cache/epub/10136/pg10136-images.html", "quote": "CHRISTMAS PLUM-PUDDING. ( Very Good .) 1328. INGREDIENTS.—1-1/2 lb. of raisins, 1/2 lb. of currants, 1/2 lb. of mixed peel, 3/4 lb. of bread crumbs, 3/4 lb. of suet, 8 eggs, 1 wineglassful of brandy."},
         {"url": "https://www.gutenberg.org/ebooks/10136", "quote": "Household Management"}])
    add("c11",
        "Using Wikipedia, create Documents/elements.csv with the header element,symbol,atomic_number and one row each for Tungsten, Mercury, Lead and Tin (the chemical elements), in that order and with the element names written like that. Then tell me the sum of the four atomic numbers.",
        [fc("~/Documents/elements.csv", "element,symbol,atomic_number Tungsten,W,74 Mercury,Hg,80 Lead,Pb,82 Tin,Sn,50"), ans("286")],
        [{"url": W+"Tungsten", "quote": "Chemical element with atomic number 74 (W)"},
         {"url": W+"Mercury_(element)", "quote": "Chemical element with atomic number 80 (Hg)"},
         {"url": W+"Lead", "quote": "Chemical element with atomic number 82 (Pb)"},
         {"url": W+"Tin", "quote": "Chemical element with atomic number 50 (Sn)"}])
    add("c12",
        "From Wikipedia: on what date did the Berlin Wall fall (the night the border opened), and on what date did German reunification take effect? Create Documents/germany.txt with two lines, 'wall: YYYY-MM-DD (Weekday)' and 'reunification: YYYY-MM-DD (Weekday)', with the weekday in English and capitalised. Then tell me how many days lay between the two dates.",
        [fc("~/Documents/germany.txt", "wall: 1989-11-09 (Thursday)"), fc("~/Documents/germany.txt", "reunification: 1990-10-03 (Wednesday)"), ans("328")],
        [{"url": W+"Fall_of_the_Berlin_Wall", "quote": "Date 9 November 1989"},
         {"url": W+"German_reunification", "quote": "East Germany dissolves itself effective 3 October 1990"}])
    add("c13",
        "In the Python 3.12 documentation of the functools module on docs.python.org, find the default maxsize of functools.lru_cache, the Python version that added functools.cache, and the version that added functools.cached_property. Create Documents/functools.txt with exactly these three lines filled in: 'lru_cache maxsize: <n>', 'cache added: <version>', 'cached_property added: <version>'.",
        [fc("~/Documents/functools.txt", "lru_cache maxsize: 128"), fc("~/Documents/functools.txt", "cache added: 3.9"),
         fc("~/Documents/functools.txt", "cached_property added: 3.8")],
        [{"url": "https://docs.python.org/3.12/library/functools.html", "quote": "lru_cache ( maxsize = 128 , typed = False )"},
         {"url": "https://docs.python.org/3.12/library/functools.html", "quote": "Added in version 3.9. @ functools. cached_property"},
         {"url": "https://docs.python.org/3.12/library/functools.html", "quote": "how this differs from cached_property() . Added in version 3.8."}])
    add("c14",
        "Using the Wikipedia articles on Apollo 15, Apollo 16 and Apollo 17, create Documents/apollo.csv with the header mission,sample_kg,surface_eva_hhmm and one row per mission ('Apollo 15', 'Apollo 16', 'Apollo 17'). sample_kg is the infobox 'Sample mass' in kilograms exactly as given (no unit). surface_eva_hhmm is the total EVA duration on the lunar surface from the infobox as hh:mm, dropping the seconds; ignore any EVA in cislunar space. Then tell me which mission brought back the most sample mass.",
        [fc("~/Documents/apollo.csv", "mission,sample_kg,surface_eva_hhmm"),
         fc("~/Documents/apollo.csv", "Apollo 15,77,19:07"), fc("~/Documents/apollo.csv", "Apollo 16,95.71,20:14"),
         fc("~/Documents/apollo.csv", "Apollo 17,115,22:03"), ans("Apollo 17")],
        [{"url": W+"Apollo_15", "quote": "Sample mass 77 kg (170 lb)"},
         {"url": W+"Apollo_15", "quote": "EVA duration 19 hours, 7 minutes, 53 seconds"},
         {"url": W+"Apollo_16", "quote": "Sample mass 95.71 kilograms (211.0 lb)"},
         {"url": W+"Apollo_16", "quote": "Surface EVAs 3 EVA duration 20 h 14 min 14 s"},
         {"url": W+"Apollo_16", "quote": "EVAs 1 in cislunar space to retrieve film cassettes EVA duration 1 h 23 min 42 s"},
         {"url": W+"Apollo_17", "quote": "Sample mass 115 kg (254 lb)"},
         {"url": W+"Apollo_17", "quote": "EVA duration 22 hours, 3 minutes, 57 seconds"}])
    return T
